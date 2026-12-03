#!/usr/bin/env bash
# Waits until an Argo CD Application is synced to the chart version that was pushed and is
# healthy, and gives up early when a pod of its namespace cannot start, instead of sitting out
# the time limit. It polls `argocd app get` and the namespace's pods; a pod counts as stuck in
# an image-pull or crash-loop state, or after three restarts during the wait.
# The expected version is .devbox/state/chart-version (written by scripts/push.sh) unless
# EXPECT_VERSION names one; with neither, any synced and healthy state ends the wait.
# Usage: app-wait.sh [application] [seconds]   (defaults: $LAB_APP, 300; flags from $ARGOCD_OPTS)
set -uo pipefail
lab=$(cd "$(dirname "$0")/.." && pwd)
app="${1:-${LAB_APP:?set LAB_APP (devbox env) or pass the application}}"; limit="${2:-300}"
read -r -a opts <<< "${ARGOCD_OPTS:-}"
expect="${EXPECT_VERSION:-$(cat "$lab/.devbox/state/chart-version" 2> /dev/null || true)}"
deadline=$((SECONDS + limit))
declare -A first

while :; do
  json=$(argocd app get "$app" "${opts[@]}" -o json 2> /dev/null) \
    || { echo "app-wait: argocd app get $app failed (is there an Argo CD token in this session?)" >&2; exit 2; }
  health=$(jq -r '.status.health.status // "Unknown"' <<< "$json")
  sync=$(jq -r '.status.sync.status // "Unknown"' <<< "$json")
  revision=$(jq -r '.status.sync.revision // "?"' <<< "$json")
  namespace=$(jq -r '.spec.destination.namespace' <<< "$json")
  error=$(jq -r '[.status.conditions[]? | select(.type | test("Error")) | .message] | first // ""' <<< "$json")

  pods=$(kubectl get pods -n "$namespace" -o json 2> /dev/null | jq -r '
    .items[] | [.metadata.name,
      (.status.containerStatuses[0].state.waiting.reason // .status.containerStatuses[0].state.terminated.reason // .status.phase),
      (.status.containerStatuses[0].restartCount // 0)] | @tsv')
  stuck=""
  while IFS=$'\t' read -r name state restarts; do
    [ -n "$name" ] || continue
    : "${first[$name]:=$restarts}"
    since=$((restarts - first[$name]))
    if [[ $state =~ CrashLoopBackOff|ImagePullBackOff|ErrImagePull|CreateContainerConfigError|InvalidImageName|OOMKilled ]] || [ "$since" -ge 3 ]; then
      stuck+="$name $state restarts=$restarts (+$since during the wait)"$'\n'
    fi
  done <<< "$pods"
  stuck=${stuck%$'\n'}

  echo "app-wait: $app sync=$sync health=$health revision=$revision${expect:+ (expected $expect)}"
  if [ "$health" = Healthy ] && [ "$sync" = Synced ] && [ -z "$stuck" ] && { [ -z "$expect" ] || [ "$revision" = "$expect" ]; }; then exit 0; fi
  if [ -n "$error" ]; then echo "app-wait: $error" >&2; exit 1; fi
  if [ -n "$stuck" ]; then
    echo "app-wait: giving up: $stuck" >&2
    while read -r pod _; do
      echo "--- kubectl logs $pod"; kubectl logs -n "$namespace" "$pod" --all-containers --tail=30 2>&1
    done <<< "$stuck"
    exit 1
  fi
  if [ $SECONDS -ge $deadline ]; then echo "app-wait: no synced and healthy $app after ${limit}s" >&2; echo "$pods" >&2; exit 1; fi
  sleep 5
done
