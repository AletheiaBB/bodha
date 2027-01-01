"""Turns one Bodha record into a page to look at. Standard library only, works offline."""
import base64
import hashlib
import html
import os
import re

import bodha

MAX_CODE_LINES = 14
MAX_NAMES = 3
STALE = ("missing", "outside", "changed", "repeated")

SCRIPT = """
const steps=[...document.querySelectorAll('.steps button')],panels=[...document.querySelectorAll('.detail')];
function pick(n){steps.forEach((b,i)=>b.setAttribute('aria-pressed',i===n));panels.forEach((p,i)=>{p.hidden=i!==n});}
steps.forEach((b,i)=>b.addEventListener('click',()=>pick(i)));
const first=c=>steps.findIndex(b=>b.classList.contains(c));
pick(Math.max(0,first('stale')>=0?first('stale'):first('new')));
"""


def rich(text):
    """Escaped text, keeping `code` and **bold**. Links become the file name."""
    text = html.escape(bodha.LINK.sub(lambda m: f"`{m.group(1)}`", text), quote=False)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)


def paragraphs(text, css=""):
    blocks = [re.sub(r"\s*\n\s*", " ", b.strip()) for b in re.split(r"\n\s*\n|\n(?=[-*] )", text) if b.strip()]
    attr = f' class="{css}"' if css else ""
    return "".join(f"<p{attr}>{rich(re.sub(r'^[-*] ', '', b))}</p>" for b in blocks)


def line_words(start, end):
    return f"line {start}" if start == end else f"lines {start} to {end}"


def code_block(repo, link):
    """The linked code as it is now, with a plain warning when it no longer matches the note."""
    state, start = bodha.link_state(repo, link)
    path = html.escape(link["path"])
    if state in ("missing", "outside"):
        return f'<p class="old">{path} no longer has this code.</p>'
    start = start or link["start"]
    end = start + link["end"] - link["start"]
    lines = bodha.file_lines(repo, link["path"])[start - 1:end]
    indent = min((len(l) - len(l.lstrip()) for l in lines if l.strip()), default=0)
    shown = [l[indent:] for l in lines[:MAX_CODE_LINES]]
    out = f'<div class="path">{path}, {line_words(start, end)}</div><pre>{html.escape(chr(10).join(shown))}</pre>'
    if len(lines) > MAX_CODE_LINES:
        out += f'<div class="path">and {len(lines) - MAX_CODE_LINES} more lines</div>'
    if state in ("changed", "repeated"):
        out += '<p class="old">This code changed after the note was written. Don\'t rely on the note.</p>'
    return out


def used_by(repo, paths):
    """{path: files that use it}, worked out from the code as it is now."""
    tracked = [p for p in bodha.all_paths(repo) if bodha.language(p)]
    resolver, out = bodha.Resolver(repo, tracked), {p: set() for p in paths}
    for path in tracked:
        for target in resolver.imports(path) & set(paths):
            out[target].add(path)
    return out


def names(paths):
    paths = sorted(paths)
    text = ", ".join(f"<code>{html.escape(os.path.basename(p))}</code>" for p in paths[:MAX_NAMES])
    return text + (f" and {len(paths) - MAX_NAMES} more" if len(paths) > MAX_NAMES else "")


def build(repo, record_path):
    with open(record_path, encoding="utf-8") as fh:
        text = fh.read()
    record = bodha.parse_record(text)
    if not record or not record["steps"]:
        raise SystemExit("bodha: this record has no \"How it works\" steps, so there is no page to show")
    states = [bodha.link_state(repo, link)[0] for link in bodha.links(text)]
    bad = sum(s in STALE for s in states)
    if "unstamped" in states:
        fresh = '<p class="fresh old">Not checked against the code yet.</p>'
    elif bad:
        fresh = f'<p class="fresh old">The code changed. {bad} of {len(states)} notes may be out of date.</p>'
    else:
        fresh = '<p class="fresh">Every note on this page still matches the code.</p>'

    users = used_by(repo, {link["path"] for s in record["steps"] for link in s["links"]})
    steps, details = [], []
    for i, step in enumerate(record["steps"], 1):
        value = f'<span class="value">{rich(step["value"])}</span>' if step["value"] else ""
        stale = any(bodha.link_state(repo, link)[0] in STALE for link in step["links"])
        kind, tag = ("stale", "Out of date") if stale else ("new", "New") if step["new"] else ("", "Already there")
        steps.append(f'<li><button class="{kind}" aria-pressed="false"><span class="tag">{i}. {tag}</span><b>{rich(step["title"])}</b>'
                     f'{value}</button></li>')
        who = set().union(*(users[link["path"]] for link in step["links"])) if step["links"] else set()
        code = "".join(code_block(repo, link) for link in step["links"])
        relies = f'<div class="path">Used by {names(who)}</div>' if who else ""
        details.append(f'<div class="detail"><div><h3>What it does</h3><p>{rich(step["does"])}</p><h3>Why it\'s there</h3>'
                       f'<p>{rich(step["why"])}</p>{relies}</div><div>{code}</div></div>')
    notes = "".join(f'<div class="{css}"><h2>{title}</h2>{paragraphs(record[key])}</div>' for key, title, css in (
        ("reason", "Why it was built this way", ""), ("breaks", "What could break", "risk")) if record[key])
    more = ""
    if record["question"]:
        more += (f'<details><summary>Can you explain it back? {rich(record["question"])}</summary>'
                 f'{paragraphs(record["answer"])}</details>')
    if record["also"]:
        more += f'<details><summary>Other files that changed</summary>{paragraphs(record["also"])}</details>'
    count = len(record["steps"])
    parts = {
        "title": html.escape(record["title"]), "intro": paragraphs(record["intro"], "lead"), "fresh": fresh,
        "how": html.escape(record["how"]), "steps": "".join(steps), "details": "".join(details),
        "columns": str(count if count <= 4 else 3),
        "notes": f'<section class="two">{notes}</section>' if notes else "",
        "more": f"<section>{more}</section>" if more else "", "script": SCRIPT,
        "script_hash": "sha256-" + base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode(),
    }
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "page.html"), encoding="utf-8") as fh:
        page = fh.read()
    return re.sub(r"\{\{(\w+)\}\}", lambda m: parts[m.group(1)], page)
