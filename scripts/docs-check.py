#!/usr/bin/env python3
"""Hold the lab's markdown to the repository it describes.

  docs-check.py        check README.md, AGENTS.md and CLAUDE.md

Fails on:
- a relative markdown link whose target does not exist;
- a path in backticks under scripts/, charts/, githooks/ or .github/ that does not exist
  (placeholders with <, *, … or $ are left alone);
- `devbox run NAME` where NAME is no script of devbox.json;
- a script of devbox.json that neither README.md nor AGENTS.md writes about.
Paths outside the repository (../, /workspace/…) are not checked: they are not here in CI.
"""
import json
import re
import sys
from pathlib import Path

lab = Path(__file__).resolve().parent.parent
docs = [lab / n for n in ("README.md", "AGENTS.md", "CLAUDE.md")]
scripts = set(json.loads((lab / "devbox.json").read_text())["shell"]["scripts"])
errors = []
named = set()

for doc in docs:
    text = doc.read_text()
    for n, line in enumerate(text.splitlines(), 1):
        where = f"{doc.name}:{n}"
        for target in re.findall(r"\]\(([^)\s]+)\)", line):
            if re.match(r"[a-z][a-z0-9+.-]*:|#", target):
                continue
            if not (doc.parent / target.split("#")[0]).exists():
                errors.append(f"{where}: the link target {target} does not exist")
        for token in re.findall(r"`([^`]+)`", line):
            if re.match(r"(scripts|charts|githooks|\.github)/", token) and not re.search(r"[<*…$ ]", token):
                if not (lab / token.rstrip(".,:;")).exists():
                    errors.append(f"{where}: {token} does not exist")
        for name in re.findall(r"devbox run ([A-Za-z][A-Za-z0-9_-]*)", line):
            named.add(name)
            if name not in scripts:
                errors.append(f"{where}: `devbox run {name}` is no script of devbox.json")

for name in sorted(scripts - named):
    errors.append(f"devbox.json: the script {name} is written about in neither README.md nor AGENTS.md")

for e in errors:
    print(f"docs-check: {e}", file=sys.stderr)
print("docs-check: FAIL" if errors else "docs-check: PASS")
sys.exit(1 if errors else 0)
