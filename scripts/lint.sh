#!/usr/bin/env bash
# The gate of the lab chart: nothing is pushed unless this passes (scripts/push.sh runs it).
# It reads a staged copy of the chart (scripts/stage-chart.sh: the PKI's chart and the mocks'
# in place), made here under .devbox/lint/chart unless one is passed, and runs
#   helm lint --strict   and   helm template | kubeconform -strict
# two ways: the defaults (values.yaml alone) and the Argo CD rendering (values-kind.yaml, the
# file the launcher's Application selects). Then it checks what no schema knows: each
# placeholder image tag is refused, the pods of the PKI, of the two Smart-ID mocks and of the
# trust list server ask for no root and no capability, and no rendered
# object is larger than Argo CD's client-side apply can carry (262144 bytes in an annotation).
# KUBE_VERSION (default 1.35.0) is the Kubernetes version for helm's capabilities and for
# kubeconform's schemas, which kubeconform downloads once into .devbox/kubeconform-cache.
# Usage: lint.sh [staged chart dir]
set -euo pipefail
lab=$(cd "$(dirname "$0")/.." && pwd)
staged="${1:-}"
if [ -z "$staged" ]; then staged="$lab/.devbox/lint/chart"; "$lab/scripts/stage-chart.sh" "$staged"; fi
[ -f "$staged/Chart.yaml" ] || { echo "lint: $staged is not a chart" >&2; exit 2; }
kube="${KUBE_VERSION:-1.35.0}"
cache="$lab/.devbox/kubeconform-cache"; out="$lab/.devbox/lint/rendered"; mkdir -p "$cache" "$out"
release=test-government-lab; namespace=test-government
# values-kind.yaml carries the placeholders scripts/push.sh stamps; the charts of the PKI, the
# trust list server and the Smart-ID v2 mock have no default tag at all. The Smart-ID v3 mock's
# chart has one (its appVersion), so the defaults render without a tag for it.
pki_tag=(--set-string ee-eid-test-pki.image.tag=lint)
mid_tag=(--set-string mobile-id-mock.image.tag=lint)
tsl_tag=(--set-string tsl-test-server.image.tag=lint)
sid_tag=(--set-string sid-mock.image.tag=lint)
sid3_tag=(--set-string smart-id-mock.image.tag=lint)
rc=0

variant() { # <label> <file name> [helm arguments…]
  local label="$1" file="$out/$2.yaml"; shift 2
  echo "== helm lint --strict ($label)"
  helm lint --strict --quiet --kube-version "$kube" "$staged" "$@" || rc=1
  echo "== helm template | kubeconform -strict ($label)"
  if helm template "$release" "$staged" --namespace "$namespace" --kube-version "$kube" "$@" > "$file"; then
    kubeconform -strict -summary -kubernetes-version "$kube" -cache "$cache" "$file" || rc=1
  else
    rc=1
  fi
}
variant "defaults" defaults "${pki_tag[@]}" "${tsl_tag[@]}" "${sid_tag[@]}"
variant "values-kind.yaml, as Argo CD renders it" kind -f "$staged/values-kind.yaml" "${pki_tag[@]}" "${mid_tag[@]}" "${tsl_tag[@]}" "${sid_tag[@]}" "${sid3_tag[@]}"

echo "== the placeholder image tags are refused"
for missing in pki_tag mid_tag tsl_tag sid_tag sid3_tag; do
  given=()
  for name in pki_tag mid_tag tsl_tag sid_tag sid3_tag; do
    declare -n one=$name
    [ "$name" = "$missing" ] || given+=("${one[@]}")
  done
  declare -n left_out=$missing
  if helm template "$release" "$staged" --namespace "$namespace" -f "$staged/values-kind.yaml" "${given[@]}" > /dev/null 2>&1; then
    echo "lint: the chart rendered without ${left_out[1]}; it must refuse that placeholder" >&2; rc=1
  else
    echo "refused without ${left_out[1]}, as it must be"
  fi
done

echo "== the pods of the PKI, the Smart-ID v2 mock, its store, the Smart-ID v3 mock and the trust list server: not root, no capability, read-only root"
for deployment in eid-test-pki sid-mock sid-mock-redis smart-id-mock tsl-test-server; do
  pod=$(yq -o=json -I=0 '.' "$out/kind.yaml" | jq -s -c --arg name "$deployment" '[.[] | select(.kind == "Deployment" and .metadata.name == $name)][0].spec.template.spec')
  jq -e '.securityContext.runAsNonRoot == true
         and (.containers | length) == 1
         and .containers[0].securityContext.readOnlyRootFilesystem == true
         and .containers[0].securityContext.allowPrivilegeEscalation == false
         and .containers[0].securityContext.capabilities == {"drop": ["ALL"]}' <<< "$pod" > /dev/null \
    || { echo "lint: the pod of $deployment is not what the \"restricted\" profile asks for" >&2; rc=1; }
done

echo "== size of every rendered object (limit 262144 bytes)"
yq -o=json -I=0 '.' "$out/kind.yaml" | while IFS= read -r object; do
  printf '%s %s\n' "${#object}" "$(printf '%s' "$object" | jq -r '.kind + "/" + .metadata.name')"
done | sort -rn > "$out/sizes.txt"
head -4 "$out/sizes.txt"
[ "$(head -1 "$out/sizes.txt" | cut -d' ' -f1)" -le 262144 ] || { echo "lint: an object is too large for Argo CD's client-side apply" >&2; rc=1; }

if [ $rc -eq 0 ]; then echo "lint: PASS ($staged, Kubernetes $kube)"; else echo "lint: FAIL ($staged)"; fi
exit $rc
