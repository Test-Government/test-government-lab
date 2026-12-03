#!/usr/bin/env bash
# Builds the Mobile-ID mock's runnable jar (Gradle task shadowJar) from a copy of its working
# tree and prints the jar's path on stdout. The copy is .devbox/build/mobile-id-mock in this
# lab: the files git tracks plus the untracked ones it does not ignore, so uncommitted work is
# built and nothing is written into the mock's checkout. The JDK is devbox's (25, the mock's
# toolchain). Gradle downloads its distribution and the dependencies when ~/.gradle lacks them;
# nothing else leaves the machine: shadowJar runs no test, and the tasks that call out
# (demoSync, fetchRefs) are never named here.
# Usage: build-mid.sh [mock checkout]   (default $MID_HOME)
set -euo pipefail
lab=$(cd "$(dirname "$0")/.." && pwd)
mid="${1:-${MID_HOME:?set MID_HOME (devbox env) or pass the mock checkout}}"
[ -f "$mid/build.gradle.kts" ] || { echo "build-mid: $mid is not the mock's checkout" >&2; exit 1; }
copy="$lab/.devbox/build/mobile-id-mock"
rm -rf "$copy"; mkdir -p "$copy"
while IFS= read -r -d '' f; do
  [ -f "$mid/$f" ] || continue                     # tracked, deleted in the working tree
  mkdir -p "$copy/$(dirname "$f")"
  cp -p "$mid/$f" "$copy/$f"
done < <(git -C "$mid" ls-files --cached --others --exclude-standard -z)
java=$(command -v java) || { echo "build-mid: no java on the PATH (run through devbox)" >&2; exit 1; }
JAVA_HOME=$(dirname "$(dirname "$(readlink -f "$java")")"); export JAVA_HOME
(cd "$copy" && sh ./gradlew --no-daemon --console=plain shadowJar) >&2
jar=$(find "$copy/build/libs" -maxdepth 1 -name 'mobile-id-mock-*-all.jar' | head -1)
[ -n "$jar" ] || { echo "build-mid: shadowJar left no mobile-id-mock-*-all.jar in $copy/build/libs" >&2; exit 1; }
echo "build-mid: $(basename "$jar"), $(wc -c < "$jar") bytes, from $(git -C "$mid" rev-parse --short=7 HEAD)$([ -z "$(git -C "$mid" status --porcelain)" ] || echo ' + uncommitted changes')" >&2
echo "$jar"
