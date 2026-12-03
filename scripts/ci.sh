#!/usr/bin/env bash
# The lab's gate, the same on a laptop, in an agent session and in CI (`devbox run ci`): the
# scripts are well formed, the markdown names what exists, and no secret is in what is
# committed. No cluster and no checkout beside this directory is needed, so the chart lint
# (`devbox run lint`) is not part of it.
set -euo pipefail
cd "$(dirname "$0")/.."

scripts/check-scripts.sh
python3 scripts/docs-check.py
# Committed history where there is one; the files themselves in a directory that is not a
# repository yet.
if git rev-parse --git-dir > /dev/null 2>&1; then
    gitleaks git --redact --no-banner .
else
    for path in README.md AGENTS.md CLAUDE.md devbox.json scripts charts githooks .github; do
        gitleaks dir --redact --no-banner "$path"
    done
fi
echo "ci: PASS"
