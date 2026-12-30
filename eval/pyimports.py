"""Ground truth for Python imports, using Jedi (the engine behind many editors).

Jedi finds the project and its import folders by itself. The one thing it
is told is what `pip install -e .` would tell it: when the project around a
file (the nearest pyproject.toml or setup.py) keeps its code in src/, that
folder is importable. Needs the `jedi` package; set EVAL_PYTHON to a
Python that has it. Reads code, never runs it.

argv[1]: repo root. stdin: one repo-relative file per line.
stdout: JSON {"file": ["resolved repo-relative file", ...]}, or null for
a file that cannot be parsed.
"""
import ast
import json
import os
import sys
import warnings

import jedi

warnings.filterwarnings("ignore")
root = os.path.realpath(sys.argv[1])


def positions(tree, lines):
    """Where each imported module or name is written: (line, column)."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.lineno, alias.col_offset + len(alias.name) - 1
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                text = lines[node.lineno - 1]
                start = text.find(node.module, text.find("from", node.col_offset) + 4)
                if start >= 0:
                    yield node.lineno, start + len(node.module) - 1
            for alias in node.names:
                if alias.name != "*":
                    yield alias.lineno, alias.col_offset + len(alias.name) - 1


def installed_src(full):
    """The src/ folder of the nearest project around this file, if it has one."""
    folder = os.path.dirname(full)
    while folder.startswith(root):
        if any(os.path.isfile(os.path.join(folder, n)) for n in ("pyproject.toml", "setup.py")):
            src = os.path.join(folder, "src")
            return [src] if os.path.isdir(src) else []
        folder = os.path.dirname(folder)
    return []


projects = {}


def project_for(full):
    base = jedi.get_default_project(full).path
    key = (str(base), tuple(installed_src(full)))
    if key not in projects:
        projects[key] = jedi.Project(base, added_sys_path=key[1])
    return projects[key]


out = {}
for rel in filter(None, sys.stdin.read().split("\n")):
    full = os.path.join(root, rel)
    try:
        with open(full, encoding="utf-8") as fh:
            source = fh.read()
        tree = ast.parse(source)
    except (OSError, SyntaxError, ValueError, RecursionError):
        out[rel] = None
        continue
    found = set()
    script = jedi.Script(source, path=full, project=project_for(full))
    for line, column in positions(tree, source.split("\n")):
        try:
            names = script.goto(line, column, follow_imports=True)
        except Exception:  # noqa: BLE001 - Jedi gives up on some code; that link is then unknown
            continue
        for name in names:
            if name.type == "module" and name.module_path:
                target = os.path.relpath(os.path.realpath(name.module_path), root).replace(os.sep, "/")
                if target.endswith(".py") and not target.startswith("..") and target != rel:
                    found.add(target)
    out[rel] = sorted(found)
json.dump(out, sys.stdout)
