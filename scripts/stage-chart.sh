#!/usr/bin/env bash
# Makes the copy of the lab chart that the lint reads and the push packages, in <dest>: the
# chart as it is in charts/test-government-lab, with the charts of the PKI, the three mocks and the
# trust list server packaged into charts/ (helm dependency update, from the checkouts Chart.yaml
# names), and with the files the trust list server's configuration names (values.yaml,
# tsl-test-server.config) written into the copy's values.yaml from examples/ of its checkout
# ($TSL_HOME). The chart's own directory keeps none of it.
# Usage: stage-chart.sh <dest dir>
set -euo pipefail
lab=$(cd "$(dirname "$0")/.." && pwd)
dest="${1:?usage: stage-chart.sh <dest dir>}"
chart="$lab/charts/test-government-lab"
# helm resolves a dependency's relative file:// path from the chart's own place, so the update
# runs there; what it writes (charts/, Chart.lock) moves into the copy.
cleanup() { rm -rf "$chart/charts" "$chart/Chart.lock"; }
trap cleanup EXIT
cleanup
helm dependency update "$chart" > /dev/null
rm -rf "$dest"; mkdir -p "$(dirname "$dest")"
cp -R "$chart" "$dest"
# The trust list server's files: two templates as text, one file as its bytes, the example
# signer's keystore and truststore.
examples="${TSL_HOME:-$lab/../TSL-test-server}/examples"
[ -d "$examples" ] || { echo "stage-chart: $examples is not a directory: set TSL_HOME to the TSL-test-server checkout" >&2; exit 1; }
for file in test-lotl-EE-4.xml.template test-tl-EE_T-30.xml.template; do
  name="$file" path="$examples/$file" yq -i '.tsl-test-server.templates.files[strenv(name)] = load_str(strenv(path))' "$dest/values.yaml"
done
# Base64 goes through a file: the larger one does not fit into an environment variable.
encoded=$(mktemp); trap 'cleanup; rm -f "$encoded"' EXIT
base64 -w0 "$examples/test-tl-EE_T-31-sk-ocsp-2011-withdrawn.xml.template" > "$encoded"
path="$encoded" yq -i '.tsl-test-server.templates.binaryFiles["as-it-is.xml"] = load_str(strenv(path))' "$dest/values.yaml"
for file in signer.keystore.p12 signer.truststore.p12; do
  base64 -w0 "$examples/$file" > "$encoded"
  name="$file" path="$encoded" yq -i '.tsl-test-server.keystores.files[strenv(name)] = load_str(strenv(path))' "$dest/values.yaml"
done
echo "stage-chart: $dest ($(yq -r '[.dependencies[] | .name + " chart " + .version] | join(", ")' "$dest/Chart.lock"))" >&2
