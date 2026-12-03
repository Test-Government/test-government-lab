#!/usr/bin/env bash
# Checks the lab's own scripts without running them: bash -n and shellcheck on every
# scripts/*.sh, a byte-compile of every scripts/*.py (into a throw-away directory).
# Usage: check-scripts.sh
set -euo pipefail
lab=$(cd "$(dirname "$0")/.." && pwd)
rc=0
for s in "$lab"/scripts/*.sh; do
  bash -n "$s" || rc=1
  shellcheck "$s" || rc=1
done
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
for p in "$lab"/scripts/*.py; do
  python3 -c 'import py_compile, sys; py_compile.compile(sys.argv[1], cfile=sys.argv[2], doraise=True)' "$p" "$tmp/out.pyc" || rc=1
done
if [ $rc -eq 0 ]; then echo "check-scripts: PASS"; else echo "check-scripts: FAIL"; fi
exit $rc
