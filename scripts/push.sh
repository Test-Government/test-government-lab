#!/usr/bin/env bash
# Pushes one lab build to the stack registry through the launcher's build sidecar: the PKI's
# image, the trust list server's image, the images of the two Smart-ID mocks, the mock's image
# and the lab chart.
#
#   push.sh               builds the mock's jar (scripts/build-mid.sh) and hands jar + chart to
#                         the sidecar: image mobile-id-mock:<id>, chart test-government-lab <id>
#                         (the build id, scripts/build-id.sh)
#   push.sh --chart-only  hands over the chart alone, for a change of the chart; the mock's
#                         image stays the one the last full push made
#                         (.devbox/state/mid-image-tag, or MID_IMAGE_TAG)
#   --pki                 with either: also builds the PKI's image from the Dockerfile of the
#                         ee-eid-test-pki checkout ($PKI_HOME), in the session's Docker daemon,
#                         as ee-eid-test-pki:dev.<UTC time>.g<commit>[.dirty]. Without it the
#                         PKI's image stays the one of the last such build
#                         (.devbox/state/pki-image-tag, or PKI_IMAGE_TAG); when there is none
#                         yet, it is built.
#   --tsl                 with either: also builds the trust list server's image from the
#                         Dockerfile of the TSL-test-server checkout ($TSL_HOME), the same way,
#                         as test-government-lab:tsl-test-server-dev.<UTC time>.g<commit>[.dirty]
#                         (.devbox/state/tsl-image-tag, or TSL_IMAGE_TAG): under the lab's own
#                         name, because the stack registry takes no repository tsl-test-server.
#   --sid                 with either: also builds the Smart-ID mock's image from the Dockerfile
#                         of the SID-mock checkout ($SID_HOME), the same way and under the
#                         lab's own name, as test-government-lab:sid-mock-dev.<UTC time>.g<commit>[.dirty]
#                         (.devbox/state/sid-image-tag, or SID_IMAGE_TAG).
#   --sid3                with either: also builds the Smart-ID v3 mock's image from the
#                         Dockerfile of the smart-id-mock checkout ($SID3_HOME), the same way
#                         and under the lab's own name, as
#                         test-government-lab:smart-id-mock-dev.<UTC time>.g<commit>[.dirty]
#                         (.devbox/state/sid3-image-tag, or SID3_IMAGE_TAG).
#
# The chart is staged (scripts/stage-chart.sh: the PKI's chart and the mock's from their
# checkouts) and has to pass the gate (scripts/lint.sh). The build id is then stamped into the
# staged copy as Chart.yaml's version, and the five image tags into its values-kind.yaml, and
# that copy is packaged into .devbox/charts/. The chart's own files are not changed. Every call
# makes a new id, so every push is a chart version Argo CD has not cached; `devbox run sync`
# deploys it.
# Needs a session with the build sidecar (the launcher's `build-image`, BUILD_NAMES holding
# ee-eid-test-pki, mobile-id-mock and test-government-lab) and, to build an
# image from a Dockerfile, with a Docker daemon; without them it stops before anything is built.
set -euo pipefail
lab=$(cd "$(dirname "$0")/.." && pwd)
mode=full build_pki=false build_tsl=false build_sid=false build_sid3=false
for argument in "$@"; do
  case $argument in
    --chart-only) mode=chart-only ;;
    --pki) build_pki=true ;;
    --tsl) build_tsl=true ;;
    --sid) build_sid=true ;;
    --sid3) build_sid3=true ;;
    *) echo "usage: push.sh [--chart-only] [--pki] [--tsl] [--sid] [--sid3]" >&2; exit 2 ;;
  esac
done
[ -n "${STACK_BUILD_DIR:-}" ] \
  || { echo "push: this session has no build sidecar (STACK_BUILD_DIR is empty; the session card says so). Nothing was pushed." >&2; exit 1; }
state="$lab/.devbox/state"; mkdir -p "$state" "$lab/.devbox/charts"

pki_tag="${PKI_IMAGE_TAG:-$(cat "$state/pki-image-tag" 2> /dev/null || true)}"
[ -n "$pki_tag" ] || build_pki=true
tsl_tag="${TSL_IMAGE_TAG:-$(cat "$state/tsl-image-tag" 2> /dev/null || true)}"
[ -n "$tsl_tag" ] || build_tsl=true
sid_tag="${SID_IMAGE_TAG:-$(cat "$state/sid-image-tag" 2> /dev/null || true)}"
[ -n "$sid_tag" ] || build_sid=true
sid3_tag="${SID3_IMAGE_TAG:-$(cat "$state/sid3-image-tag" 2> /dev/null || true)}"
[ -n "$sid3_tag" ] || build_sid3=true
if [ $build_pki = true ]; then pki="${PKI_HOME:?set PKI_HOME (devbox env): the ee-eid-test-pki checkout}"; fi
if [ $build_tsl = true ]; then tsl="${TSL_HOME:?set TSL_HOME (devbox env): the TSL-test-server checkout}"; fi
if [ $build_sid = true ]; then sid="${SID_HOME:?set SID_HOME (devbox env): the SID-mock checkout}"; fi
if [ $build_sid3 = true ]; then sid3="${SID3_HOME:?set SID3_HOME (devbox env): the smart-id-mock checkout}"; fi
if [ $build_pki = true ] || [ $build_tsl = true ] || [ $build_sid = true ] || [ $build_sid3 = true ]; then
  [ -n "${DOCKER_HOST:-}" ] \
    || { echo "push: an image is built from its Dockerfile, and this session has no Docker daemon (DOCKER_HOST is empty; the session card says so). Nothing was pushed." >&2; exit 1; }
fi

# The tag of an image built from a checkout's Dockerfile: when, and from which commit.
checkout_tag() { # <checkout>
  local dirty=""; [ -z "$(git -C "$1" status --porcelain)" ] || dirty=.dirty
  echo "dev.$(date -u +%Y%m%dT%H%M%S).g$(git -C "$1" rev-parse HEAD | cut -c 1-7)$dirty"
}

staged="$lab/.devbox/push/chart"
"$lab/scripts/stage-chart.sh" "$staged"
"$lab/scripts/lint.sh" "$staged"

id=$("$lab/scripts/build-id.sh")
if [ $build_pki = true ]; then
  pki_tag=$(checkout_tag "$pki")
  echo "push: PKI image tag $pki_tag"
  build-image --dockerfile "$pki/Dockerfile" "$pki" --name ee-eid-test-pki --tag "$pki_tag"
  printf '%s\n' "$pki_tag" > "$state/pki-image-tag"
fi
if [ $build_tsl = true ]; then
  tsl_tag=tsl-test-server-$(checkout_tag "$tsl")
  echo "push: trust list server image tag $tsl_tag; Smart-ID mock image tag $sid_tag"
  build-image --dockerfile "$tsl/Dockerfile" "$tsl" --name test-government-lab --tag "$tsl_tag"
  printf '%s\n' "$tsl_tag" > "$state/tsl-image-tag"
fi
if [ $build_sid = true ]; then
  sid_tag=sid-mock-$(checkout_tag "$sid")
  echo "push: Smart-ID mock image tag $sid_tag"
  build-image --dockerfile "$sid/Dockerfile" "$sid" --name test-government-lab --tag "$sid_tag"
  printf '%s\n' "$sid_tag" > "$state/sid-image-tag"
fi
if [ $build_sid3 = true ]; then
  sid3_tag=smart-id-mock-$(checkout_tag "$sid3")
  echo "push: Smart-ID v3 mock image tag $sid3_tag"
  build-image --dockerfile "$sid3/Dockerfile" "$sid3" --name test-government-lab --tag "$sid3_tag"
  printf '%s\n' "$sid3_tag" > "$state/sid3-image-tag"
fi
if [ "$mode" = full ]; then
  jar=$("$lab/scripts/build-mid.sh")
  tag=$id
else
  tag="${MID_IMAGE_TAG:-$(cat "$state/mid-image-tag" 2> /dev/null || true)}"
  [ -n "$tag" ] || { echo "push: --chart-only needs the tag of a mock image already pushed: run a full push first, or set MID_IMAGE_TAG" >&2; exit 1; }
fi
yq -i ".version = \"$id\"" "$staged/Chart.yaml"
yq -i ".ee-eid-test-pki.image.tag = \"$pki_tag\"" "$staged/values-kind.yaml"
yq -i ".mobile-id-mock.image.tag = \"$tag\"" "$staged/values-kind.yaml"
yq -i ".tsl-test-server.image.tag = \"$tsl_tag\"" "$staged/values-kind.yaml"
yq -i ".sid-mock.image.tag = \"$sid_tag\"" "$staged/values-kind.yaml"
yq -i ".smart-id-mock.image.tag = \"$sid3_tag\"" "$staged/values-kind.yaml"
helm template test-government-lab "$staged" -f "$staged/values-kind.yaml" > /dev/null   # the stamped copy renders
pkg=$(helm package "$staged" -d "$lab/.devbox/charts" | sed 's/.*: //')
[ -f "$pkg" ] || { echo "push: helm package produced no file" >&2; exit 1; }

echo "push: build id $id; chart $(basename "$pkg"); mock image tag $tag; PKI image tag $pki_tag; trust list server image tag $tsl_tag"
if [ "$mode" = full ]; then
  # Java 25 is the mock's toolchain; the buildpacks' default JVM is older.
  build-image "$jar" --name mobile-id-mock --tag "$tag" --chart "$pkg" --env BP_JVM_VERSION=25
  printf '%s\n' "$tag" > "$state/mid-image-tag"
else
  build-image --chart "$pkg"
fi
printf '%s\n' "$id" > "$state/chart-version"
echo "push: pushed chart test-government-lab $id with mobile-id-mock:$tag, ee-eid-test-pki:$pki_tag, test-government-lab:$tsl_tag, test-government-lab:$sid_tag and test-government-lab:$sid3_tag. Next: devbox run sync"
