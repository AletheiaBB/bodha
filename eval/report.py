#!/usr/bin/env python3
"""Turn eval/results.json into Markdown tables with 95% confidence intervals.

    python3 eval/report.py [RESULTS] [--write-compact OUT]

Reads raw results from eval/run.py or the compact form it can write.

Intervals come from a bootstrap over repos (2,000 resamples), because
commits from the same repo are not independent. Rates with no repo
structure use the Wilson interval.
"""

import json
import math
import random
import statistics
import sys

ITERATIONS = 2000
FLAGGED = {"changed", "missing", "ambiguous"}  # check tells the reader to look again


def wilson(k, n, z=1.96):
    if n == 0:
        return (float("nan"),) * 3
    p = k / n
    d = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return p, max(0.0, mid - half), min(1.0, mid + half)


def bootstrap(groups, metric, seed=1):
    """groups: per-repo tallies. metric: tallies-summed -> value. Returns (value, low, high)."""
    def total(gs):
        out = {}
        for g in gs:
            for k, v in g.items():
                out[k] = out.get(k, 0) + v
        return out

    point = metric(total(groups))
    if not groups:
        return point, point, point
    rng = random.Random(seed)
    samples = sorted(v for v in (metric(total(rng.choices(groups, k=len(groups)))) for _ in range(ITERATIONS))
                     if not math.isnan(v))
    if not samples:
        return point, point, point
    return point, samples[int(0.025 * len(samples))], samples[int(0.975 * len(samples)) - 1]


def ratio(a, b):
    return lambda t: t.get(a, 0) / t[b] if t.get(b) else float("nan")


def f1(t):
    p = t["both"] / t["ours"] if t.get("ours") else float("nan")
    r = t["both"] / t["truth"] if t.get("truth") else float("nan")
    return 2 * p * r / (p + r) if p + r else float("nan")


def fmt(v):
    value, low, high = v
    if math.isnan(value):
        return "n/a"
    return f"{100 * value:.1f}% ({100 * low:.1f}-{100 * high:.1f})"


def cases(results, **where):
    for r in results:
        if all(r.get(k) == v for k, v in where.items()):
            yield r, [c for c in r["cases"] if "crash" not in c]


def connection_groups(results, lang=None, **where):
    groups = []
    for r, cs in cases(results, **where):
        if lang and r["language"] not in lang:
            continue
        t = {"ours": 0, "truth": 0, "both": 0}
        for c in cs:
            for k in t:
                t[k] += c["connections"][k]
        groups.append(t)
    return groups


def tally(rows):
    """Collapse per-link rows into counts per (horizon, link type)."""
    out = {}
    for row in rows:
        t = out.setdefault(f"{row['horizon']}/{row['kind']}", dict.fromkeys(
            ("tp", "fp", "fn", "tn", "pos", "neg", "n", "silent_bodha", "silent_plain"), 0))
        flagged, stale = row["verdict"] in FLAGGED, row["stale"]
        t["tp"] += flagged and stale
        t["fp"] += flagged and not stale
        t["fn"] += (not flagged) and stale
        t["tn"] += (not flagged) and not stale
        t["pos"] += stale
        t["neg"] += not stale
        t["n"] += 1
        t["silent_bodha"] += (not flagged) and stale
        t["silent_plain"] += not row["plain_ok"]
    return out


def compact(data):
    """Smaller results: counts per commit instead of one row per link."""
    for r in data["results"]:
        for c in r["cases"]:
            if isinstance(c.get("staleness"), list):
                c["staleness"] = tally(c["staleness"])
            if "connections" in c:
                c["connections"].pop("missed", None)
                c["connections"].pop("extra", None)
    return data


def stale_groups(results, horizon=None, kind=None, **where):
    groups = []
    for _, cs in cases(results, **where):
        t = {}
        for c in cs:
            for key, counts in c["staleness"].items():
                h, k = key.split("/")
                if (horizon and int(h) != horizon) or (kind and k != kind):
                    continue
                for name, v in counts.items():
                    t[name] = t.get(name, 0) + v
        groups.append(t)
    return groups


def precision(t):
    flagged = t.get("tp", 0) + t.get("fp", 0)
    return t.get("tp", 0) / flagged if flagged else float("nan")


def recall(t):
    return t.get("tp", 0) / t["pos"] if t.get("pos") else float("nan")


def stale_f1(t):
    p, r = precision(t), recall(t)
    return 2 * p * r / (p + r) if p + r else float("nan")


def fpr(t):
    return t.get("fp", 0) / t["neg"] if t.get("neg") else float("nan")


def main():
    args = sys.argv[1:]
    path = args[0] if args else "eval/results.json"
    with open(path) as fh:
        data = compact(json.load(fh))
    if len(args) == 3 and args[1] == "--write-compact":
        with open(args[2], "w") as fh:
            json.dump(data, fh, separators=(",", ":"))
    results = [r for r in data["results"] if r["status"] == "ok"]
    all_cases = [c for r in results for c in r["cases"]]
    ok_cases = [c for c in all_cases if "crash" not in c]
    lines = []
    w = lines.append

    w("### Sample")
    w("")
    w("| Group | Repos | Commits | Languages |")
    w("|---|---|---|---|")
    for group, label in (("broad", "Broad sample"), ("ai", "AI-written commits")):
        rs = [r for r in results if r["group"] == group and r["cases"]]
        langs = sorted({r["language"] for r in rs})
        w(f"| {label} | {len(rs)} | {sum(len(r['cases']) for r in rs)} | {', '.join(langs)} |")
    w("")

    w("### 1. File connections (who imports whom)")
    w("")
    w("| Slice | Precision | Recall | F1 |")
    w("|---|---|---|---|")
    slices = [("All", {}, None), ("Broad sample", {"group": "broad"}, None), ("AI-written commits", {"group": "ai"}, None),
              ("Python", {}, {"Python"}), ("JavaScript / TypeScript", {}, {"JavaScript", "TypeScript"}), ("Go", {}, {"Go"})]
    for label, where, lang in slices:
        g = connection_groups(results, lang, **where)
        w(f"| {label} | {fmt(bootstrap(g, ratio('both', 'ours')))} | {fmt(bootstrap(g, ratio('both', 'truth')))} | "
          f"{fmt(bootstrap(g, f1))} |")
    w("")

    w("### 2. Detecting out-of-date links")
    w("")
    w("Positive = the linked lines were edited or deleted, per `git blame --reverse`.")
    w("")
    w("| Commits later | Links | Stale | Precision | Recall | F1 | False-positive rate |")
    w("|---|---|---|---|---|---|---|")
    for h in (10, 50, 200, None):
        g = stale_groups(results, horizon=h)
        n, pos = sum(x.get("n", 0) for x in g), sum(x.get("pos", 0) for x in g)
        w(f"| {h or 'All'} | {n} | {pos} | {fmt(bootstrap(g, precision))} | {fmt(bootstrap(g, recall))} | "
          f"{fmt(bootstrap(g, stale_f1))} | {fmt(bootstrap(g, fpr))} |")
    w("")
    w("| Link type | Links | F1 | Silent failures, Bodha | Silent failures, plain line link |")
    w("|---|---|---|---|---|")
    for kind, label in (("block", "Changed lines"), ("function", "Whole Python function")):
        g = stale_groups(results, kind=kind)
        w(f"| {label} | {sum(x.get('n', 0) for x in g)} | {fmt(bootstrap(g, stale_f1))} | "
          f"{fmt(bootstrap(g, ratio('silent_bodha', 'n')))} | {fmt(bootstrap(g, ratio('silent_plain', 'n')))} |")
    w("")
    w("A silent failure is a link that points at changed or different code with no warning.")
    w("")

    w("### 3. Reliability and speed")
    w("")
    times = sorted(c["connections"]["seconds"] for c in ok_cases)
    sizes = sorted(c["connections"]["tracked"] for c in ok_cases)
    crashes = len(all_cases) - len(ok_cases)
    rate, low, high = wilson(crashes, len(all_cases))
    w("| Measure | Value |")
    w("|---|---|")
    w(f"| Crashes | {crashes} of {len(all_cases)} runs ({100 * rate:.1f}%, 95% CI {100 * low:.1f}-{100 * high:.1f}) |")
    if times:
        p95 = times[min(len(times) - 1, int(0.95 * len(times)))]
        w(f"| Time per `facts` run | median {statistics.median(times):.2f}s, p95 {p95:.2f}s, max {times[-1]:.2f}s |")
        w(f"| Repo size (source files) | median {int(statistics.median(sizes))}, max {sizes[-1]} |")
    w("")

    w("### 4. Language coverage")
    w("")
    w("Every commit in each repo's last 100, not only the ones tested above.")
    w("")
    w("| Group | Changed source lines | In languages Bodha reads |")
    w("|---|---|---|")
    for group, label in (("broad", "Broad sample"), ("ai", "AI-written commits")):
        rs = [r for r in results if r["group"] == group and r.get("coverage")]
        tot = sum(r["coverage"]["lines"] for r in rs)
        sup = sum(r["coverage"]["supported"] for r in rs)
        w(f"| {label} | {tot:,} | {100 * sup / tot:.1f}% |" if tot else f"| {label} | 0 | n/a |")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
