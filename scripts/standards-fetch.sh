#!/usr/bin/env bash
# The specifications and documents the stack's supply-chain work cites (SLSA, GitHub's artifact
# attestations, the source-track tooling, Renovate's datasources), copied whole into the notes:
#
#   devbox run standards-fetch            all sets
#   devbox run standards-fetch slsa-v1.2  only these sets
#   devbox run standards-fetch --list     the table
#
# Every source is a file of a public GitHub repository, read with `gh api` at the commit a branch
# or tag points to on the day; nothing else is fetched (the pages of slsa.dev and docs.github.com
# are built from these files). Each copy starts with a comment naming repository, commit, path,
# date and the SHA-256 of the text below it. The index, README.md of the output directory, is
# rewritten from what is on disk and ends with what is cited but not held, and why.
#
# Output: /workspace/notes/reference/standards (STANDARDS_OUT). Notes only, never a repository:
# wholesale copies of other people's texts.
set -euo pipefail

out=${STANDARDS_OUT:-/workspace/notes/reference/standards}
today=$(date -u +%Y-%m-%d)

# set | repository | ref | paths (space separated; a path ending in / takes every .md in it)
sources() {
    cat <<'EOF'
slsa-v1.2|slsa-framework/slsa|releases/v1.2|spec/
slsa-draft|slsa-framework/slsa|main|spec/dependency-track.md spec/dependency-provenance.md spec/build-env-track-basics.md spec/attested-build-env-levels.md spec/whats-new.md
slsa-blog|slsa-framework/slsa|main|www/_posts/2025-11-24-announce-slsa-v1.2.md
slsa-source-tool|slsa-framework/source-tool|main|README.md GETTING_STARTED.md docs/DESIGN.md docs/REQUIREMENTS_MAPPING.md policy/README.md
slsa-actions|slsa-framework/actions|main|README.md verify/source/README.md verify/vsa/README.md verify/build/README.md attest/actions/README.md .github/workflows/compute_slsa_source.yml
slsa-source-policies|slsa-framework/source-policies|main|README.md
github-attestations|github/docs|main|content/actions/concepts/security/artifact-attestations.md content/actions/how-tos/secure-your-work/use-artifact-attestations/
actions-attest|actions/attest|main|README.md
actions-attest-build-provenance|actions/attest-build-provenance|main|README.md
actions-attest-sbom|actions/attest-sbom|main|README.md
gittuf|gittuf/gittuf|main|README.md
renovate|renovatebot/renovate|main|lib/modules/datasource/custom/readme.md lib/modules/datasource/docker/readme.md docs/usage/docker.md
artifacthub|artifacthub/hub|master|docs/helm_annotations.md
homelab|teststuffstash/homelab|master|docs/slsa.md docs/renovate.md docs/tofu-state.md
EOF
}

# Cited in the plan, not held, and why. One per line: name | reason.
not_held() {
    cat <<'EOF'
gh attestation verify / download (cli.github.com/manual)|generated from the gh source, not a file of a repository; read as a web page on 2026-12-03
GitHub's security hardening guide for Actions|its file in github/docs was not located; read as a web page on 2026-12-03, where it says nothing about caches in release builds
gittuf's SLSA page (gittuf.dev/documentation/consumers/slsa)|the site's source was not located; read as a web page on 2026-12-03 ("experimental", source provenance "TODO")
slsa.dev/how-to pages|not read
EOF
}

if [ "${1:-}" = --list ]; then
    sources
    exit 0
fi

api() {
    gh api "$@"
}

fetch_set() {
    local set=$1 repo=$2 ref=$3 paths=$4 sha dir path name
    sha=$(api "repos/$repo/commits/$ref" --jq .sha)
    dir=$out/$set
    rm -rf "$dir"
    mkdir -p "$dir"
    for path in $paths; do
        if [ "${path%/}" != "$path" ]; then
            api "repos/$repo/contents/${path%/}?ref=$sha" --jq '.[] | select(.type == "file" and (.name | endswith(".md"))) | .path'
        else
            printf '%s\n' "$path"
        fi
    done > "$dir/.paths"
    while IFS= read -r path; do
        name=$(printf '%s' "$path" | tr '/' '_')
        name=${name#.}
        case $name in *.md) ;; *) name=$name.md ;; esac
        api "repos/$repo/contents/$path?ref=$sha" -H 'Accept: application/vnd.github.raw' > "$dir/.body"
        {
            printf '<!-- %s %s\n' "$repo" "$path"
            printf '     https://github.com/%s/blob/%s/%s\n' "$repo" "$sha" "$path"
            printf '     ref %s, fetched %s, sha256 %s -->\n\n' "$ref" "$today" "$(sha256sum < "$dir/.body" | cut -d' ' -f1)"
            case $path in
                *.md) cat "$dir/.body" ;;
                *) printf '```\n'; cat "$dir/.body"; printf '```\n' ;;
            esac
        } > "$dir/$name"
        printf '%s: %s\n' "$set" "$name"
    done < "$dir/.paths"
    printf '%s|%s|%s|%s\n' "$repo" "$ref" "$sha" "$today" > "$dir/.source"
    rm -f "$dir/.paths" "$dir/.body"
}

wanted=" $* "
mkdir -p "$out"
while IFS='|' read -r set repo ref paths; do
    if [ $# -gt 0 ] && [ "${wanted#* "$set" }" = "$wanted" ]; then
        continue
    fi
    fetch_set "$set" "$repo" "$ref" "$paths"
done < <(sources)

# The index, from what is on disk.
# shellcheck disable=SC2016 # the backticks are Markdown's, nothing is to expand
{
    printf '# Reference documents: supply chain (SLSA, attestations, source track, Renovate)\n\n'
    printf 'Whole copies of the texts `notes/slsa-plan.md` cites, written by `devbox run standards-fetch`\n'
    printf '(`test-government-lab/scripts/standards-fetch.sh`). Notes only. Cite as `<set>/<file>`, with the\n'
    printf 'heading. Each file names its repository, commit and fetch date in its first lines.\n'
    while IFS='|' read -r set _ _ _; do
        [ -f "$out/$set/.source" ] || continue
        IFS='|' read -r repo ref sha fetched < "$out/$set/.source"
        printf '\n## %s\n\n`%s` at `%s` (`%s`), fetched %s.\n\n' "$set" "$repo" "$ref" "${sha:0:12}" "$fetched"
        for f in "$out/$set"/*.md; do
            title=$(grep -m1 -E '^(title: |# )' "$f" | sed -E 's/^title: *//; s/^# *//; s/^"(.*)"$/\1/' || true)
            printf -- '- [%s](%s/%s)%s\n' "$(basename "$f")" "$set" "$(basename "$f")" "${title:+: $title}"
        done
    done < <(sources)
    printf '\n## Not held\n\n'
    while IFS='|' read -r name reason; do
        printf -- '- %s: %s.\n' "$name" "$reason"
    done < <(not_held)
} > "$out/README.md"
printf 'index: %s/README.md\n' "$out"
