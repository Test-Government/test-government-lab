#!/usr/bin/env bash
# Prints the build id of one lab push: the mock image's tag and the lab chart's version in one.
#   <mock version without -SNAPSHOT>-dev.<UTC yyyymmddTHHMMSS>.g<7 digits of the mock's commit>[.dirty]
# The mock's version comes from its own reader (scripts/version.sh project). The time is the
# push's, not the commit's: Argo CD caches a chart by version, so two pushes of one commit need
# two versions, and a later one has to sort higher (the time stamp is one alphanumeric
# pre-release identifier of fixed width, compared as text). ".dirty" marks a mock working tree
# with uncommitted changes. BUILD_ID, when set, is checked and printed instead, so that steps
# can share one id.
# Usage: build-id.sh [mock checkout]   (default $MID_HOME)
set -euo pipefail
mid="${1:-${MID_HOME:?set MID_HOME (devbox env) or pass the mock checkout}}"
form='^[0-9]+\.[0-9]+\.[0-9]+-dev\.[0-9]{8}T[0-9]{6}\.g[0-9a-f]{7}(\.dirty)?$'
if [ -n "${BUILD_ID:-}" ]; then
  [[ $BUILD_ID =~ $form ]] || { echo "build-id: BUILD_ID '$BUILD_ID' is not <x.y.z>-dev.<yyyymmddTHHMMSS>.g<sha>[.dirty]" >&2; exit 1; }
  echo "$BUILD_ID"; exit 0
fi
version=$(sh "$mid/scripts/version.sh" project)
sha=$(git -C "$mid" rev-parse HEAD | cut -c 1-7)
dirty=""; [ -z "$(git -C "$mid" status --porcelain)" ] || dirty=.dirty
id="${version%-SNAPSHOT}-dev.$(date -u +%Y%m%dT%H%M%S).g$sha$dirty"
[[ $id =~ $form ]] || { echo "build-id: '$id' is not a build id (mock version '$version')" >&2; exit 1; }
echo "$id"
