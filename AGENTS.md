# test-government-lab — for agents

Two things are written here. Part 1 is this repository: the lab that runs the Test-Government
test doubles together. Part 2 is the stack around it: an agent session of the stack starts in
this directory, so the rules for working in the other repositories are here too. The ground
rules of the container a session runs in (tokens, git, no client facts in repositories) are in
`/workspace/CLAUDE.local.md`, which is not part of this repository.

## Part 1: the lab

### Toolchain, and what a deployment needs

- **This directory's `devbox.json` is also the lab's toolchain**: helm, kubeconform, yq and
  shellcheck for the lab chart and scripts, a JDK 25 for the mock's jar, kubectl and argocd for
  the kind cluster, the docker CLI for the session's Docker daemon, crane to read ghcr.io.
  `devbox run ci`, `devbox run lint` and `devbox run check-scripts` need no cluster.
- **The lab deploys through the launcher's kind mechanism, when the session has it.** The
  session card must show all three, or nothing can be deployed and nothing may be claimed to
  run: **kubectl (kind)** with a token, **build-image** with the names `ee-eid-test-pki`,
  `mobile-id-mock` and `test-government-lab` (`sid-mock` and `tsl-test-server` are allowed too,
  for when the lab builds those images), **argocd** with a token for the Application `test-government-lab`.
  They come from the launcher's stack conf (`KIND_CLUSTER`, `BUILDER_IMAGE`, `BUILD_NAMES`,
  `ARGO_APPS`), which the human edits on the host. `helm install/upgrade` and `kubectl apply` of
  the chart are not the way in: Argo CD owns the namespace's objects and reverts other edits.

### The deployment (`charts/test-government-lab`, `scripts/`)

One chart, one Argo CD Application, one namespace (`test-government`, Pod Security `baseline`):

- **`eid-test-pki`**: the PKI's own chart (`../ee-eid-test-pki/helm/ee-eid-test-pki`) as a
  `file://` dependency, with an image built from the Dockerfile of the `ee-eid-test-pki`
  checkout in the session's Docker daemon (`build-image --dockerfile`). So the branch that is
  checked out there is the PKI that runs: uid 101, no capability, read-only root. The
  Deployment and Service keep the name `eid-test-pki` (`fullnameOverride`). `devbox run push
  --pki` builds the image again; without the flag the last one stays. Everything the PKI issues
  is lost with its pod; restart the mock after it
  (`kubectl rollout restart deployment/mobile-id-mock`), because the mock keeps certificates.
- **`mobile-id-mock`**: the mock's own chart (`../mobile-id-mock/helm/mobile-id-mock`) as a
  `file://` dependency, with an image the build sidecar makes from the shadow jar (Paketo
  buildpacks, Java 25). `values-kind.yaml` says how that image differs from the Dockerfile's.
- **`sid-mock`**: the Smart-ID v2 mock's own chart (`../SID-mock/helm/sid-mock`) as a `file://`
  dependency, so the branch that is checked out there has to have the chart, with an image
  built from that checkout's Dockerfile (`build-image --dockerfile`, `devbox run push --sid`;
  without the flag the last one stays), pushed as `test-government-lab:sid-mock-<tag>` as the
  trust list server's is. The kind node pulls the chart's own store (`docker.io/valkey/valkey`)
  from Docker Hub. The Deployments are `sid-mock` and `sid-mock-redis`. `config.pki-url` points at the lab PKI: the
  mock signs with certificates the PKI issues (CA `community-eidq2024e`), and is restarted
  after the PKI's pod was replaced, as the Mobile-ID mock is.
- **`smart-id-mock`**: the Smart-ID v3 mock's own chart (`../smart-id-mock/helm/smart-id-mock`)
  as a `file://` dependency, beside the v2 mock: another program, with its own address and
  accounts. Its image is built from that checkout's Dockerfile (`build-image --dockerfile`,
  `devbox run push --sid3`; without the flag the last one stays) and pushed as
  `test-government-lab:smart-id-mock-<tag>`. One Deployment, `smart-id-mock`: sessions are in
  the pod's memory, there is no store. `pki.baseUrl` points at the lab PKI (CA
  `community-eidq2024e` for a qualified account, `community-eidnq2021e` for a non-qualified
  one); it is restarted after the PKI's pod was replaced, as the other mocks are. Nothing in
  the lab follows a device link, so `DEVICE_LINK_BASE` stays the chart's default.
- **`tsl-test-server`**: the trust list server's own chart
  (`../TSL-test-server/helm/tsl-test-server`) as a `file://` dependency, so the branch that is
  checked out there has to have the chart, with an image built from that checkout's Dockerfile
  (`build-image --dockerfile`, `devbox run push --tsl`; without the flag the last one stays).
  The image goes to the stack registry as `test-government-lab:tsl-test-server-<tag>`: the
  registry takes no repository `tsl-test-server`. Its configuration is in `values.yaml`; the
  templates and keystores it names are put into the staged values by `scripts/stage-chart.sh`
  from `examples/` of the checkout. It signs with the repository's public example key.
- **From the jail**: the kind node, `http://<cluster>-control-plane:<port>`: the mock on 30080
  (`/mid-api`), the Smart-ID mock on 30666 (`/smart-id-rp/v2`, `/users`), the Smart-ID v3 mock
  on 30667 (`/smart-id-rp/v3`, `/admin/accounts`), the trust list server on 31083
  (`/lotl.xml`, `/EE_T.xml`), the PKI on 31080 (certificates, CRLs, trust bundles), 31081 (OCSP), 31082
  (management API, no authentication: it issues certificates and hands out their keys) and
  31084 (its metrics).
- **Metrics**: each component serves the Prometheus text format, whatever the chart says: the
  mock at `/metrics`, the Smart-ID mock at `/prometheus`, the trust list server at
  `/actuator/prometheus`, the PKI at `/metrics` on a port of its own, the Smart-ID v3 mock at
  `/metrics`. The lab sets `metrics.podAnnotations.enabled` on all five; the cluster has no
  Prometheus, `smoke` reads the endpoints.
- `values-kind.yaml` is the file the launcher's Application selects. `scripts/push.sh` stamps
  the build id into a staged copy (`.devbox/push/chart`): the chart's own files stay as they are.
- `.devbox/` holds everything generated: staged charts, packages, the copy of the mock that
  Gradle builds in, the state of the last push. Nothing is written into the other repositories.

#### The loop

```sh
devbox run ci              # check-scripts, the documentation check, the secret scan: what the repository's CI runs
devbox run check-scripts   # bash -n, shellcheck, py_compile of scripts/
devbox run lint            # stage the chart (the five charts, the trust list server's files), helm lint --strict, kubeconform -strict
devbox run push            # lint, build the mock's jar, build-image: image + chart under one build id
devbox run push --pki      # the same, and the PKI's image from its Dockerfile first
devbox run push --tsl      # the same, and the trust list server's image from its Dockerfile first
devbox run push --sid      # the same, and the Smart-ID mock's image from its Dockerfile first
devbox run push --sid3     # the same, and the Smart-ID v3 mock's image from its Dockerfile first
devbox run sync            # argocd app sync, then wait for that chart version, synced and healthy
devbox run smoke           # health, version, failure accounts, the PKI's endpoints, the two Smart-ID mocks, the trust lists, the metrics of all five
devbox run smoke --ok-flow # also the OK flows, chain, OCSP, CertificateProfileSpec, a certificate of the Smart-ID v3 mock
devbox run standards-fetch # the reference documents into /workspace/notes/reference/standards
devbox run repo-state      # where a repository stands: checkout, pull requests, a bot's merged and stuck updates, runs, what is published and what is not
devbox run build-mid       # only the mock's jar, in a copy under .devbox/ (push does this itself)
devbox run build-id        # print the build id a push would stamp: the version of the mock, the time, the lab's state
devbox run app-wait        # wait for the Application to be synced and healthy (sync does this itself)
devbox run app-status      # argocd app get of the lab's Application
devbox run versions        # the versions of the toolchain
```

`devbox run push --chart-only` pushes the chart alone (a change of the chart) and keeps the
mock image of the last full push. Every push is a new chart version; Argo CD does not deploy a
version it has already seen. The OK flows need a PKI that has the mock's issuing CA (`pki.ca`,
`community-eidq2021e`), so the PKI checkout has to be on a branch that has it. Nothing in the lab
calls SK's DEMO service, and nothing may.

### This repository's own checks and pushes

- `devbox run ci` is the gate, here and in the repository's CI (`.github/workflows/ci.yml` calls
  the organisation's shared job): the scripts parse and pass shellcheck, every path and every
  `devbox run …` the markdown names exists, every script of `devbox.json` is written about
  here, and gitleaks finds no secret. The chart lint is not in it: it needs the five checkouts
  beside this directory, which CI does not have.
- Its owners push to `main` directly: that is their bypass of the organisation's ruleset, and
  nobody else's. An agent changes files here and says so; committing and pushing the lab are
  the owner's, and no token an agent session works with covers it. `githooks/pre-push` runs
  the gate before a push (`git config core.hooksPath githooks`, once per clone).
- A pull request from anybody else needs an owner's approval. What it changes is obeyed or run
  later: this file is the instructions of every session of the stack, and `devbox.json` and
  `scripts/` run on the machine of whoever works here. So a pull request from a fork is read
  before it is checked out, and nothing of it is run outside a jail.
- It is public. No client fact, no secret, nothing from the read-only views (Part 2).

## Part 2: the stack around it

`/workspace` holds one stack: the Test-Government organisation's open-source test doubles for
Estonian eID (mocks, a test PKI, a test TSL server, a DD4J test application) plus the
organisation's own `.github` repository.

### Remotes and pushing

- **`origin` is the real repository** (`Test-Government/<repo>`), not a fork. There is no
  `upstream`. The session card says so; the base card's fork/upstream wording does not apply.
- Pushes are branches only, and the human's (`! git push`). The default branch is gated by a
  ruleset: changes land through a pull request the human merges. Tags are the human's.
- **`org-github` (`Test-Government/.github`)** holds the organisation's rules and the state of
  the work: read its `AGENTS.md`, `NEXT.md` and `ROADMAP.md` before touching any repo. Its `main`
  takes pull requests only, owners included.

### Tooling for the other repositories

- **`gh` comes from this directory's `devbox.json`**; without it there is no `gh`. Run from here:
  `devbox run -- gh … -R Test-Government/<repo>`: without `-R`, `gh` here means the lab's own
  repository.
- **Each repository gets its own `devbox.json` with a `ci` script** (`devbox run ci`), as
  `org-github/ROADMAP.md` describes; `mobile-id-mock` and `org-github` have theirs. A repository
  without one has no toolchain yet: that is the work, not a mismatch. Nothing is installed
  globally.

### Maintaining a repository

`/maintain [repository]` (`.claude/skills/maintain/SKILL.md`) is the pass over a repository
that has been left alone: it starts from `devbox run repo-state <repository>`
(`scripts/repo-state.py`, mobile-id-mock without a name), which reads the checkout, GitHub and
ghcr.io and marks with `!` what somebody should look at. It changes nothing. A green `publish`
run that published nothing and merges that are in no published version are what it is for.
Where Renovate's pull requests merge by themselves (mobile-id-mock), the pass is also their
reader: it reads each merged update with its release notes, after the fact, and leaves on the
pull request the label `read` and a comment with what the reading came to, so that anybody's
pass goes on where the last one stopped.

### Repositories

| Path | Branch | Note |
|---|---|---|
| `mobile-id-mock` | `main` | Mobile-ID mock; every merge to `main` that passes its gates is a release: image `vx.y.z` and chart `x.y.z` on ghcr.io, no git tag |
| `SID-mock` | `master` | Smart-ID RP API **v2** mock. No new work; nobody maintains it, it gets fixed if it breaks for someone still using it |
| `smart-id-mock` | `main` | Smart-ID RP API v3 mock; runs in the lab beside the v2 mock (`SID-mock`). Has its own `CLAUDE.md` |
| `ee-eid-test-pki` | `main` | Test PKI; has its own `CLAUDE.md` |
| `TSL-test-server` | `main` | Trust list server; no ruleset on `main` yet, so nothing but a pull request goes there |
| `mock-ocsp` | `master` | |
| `DD4J-test-application` | `main` | |
| `org-github` | `main` | Organisation `.github`: tofu (applied by an owner on the host), templates, shared CI, the plan |

### The read-only views (`/reads/siva`, `/reads/siga`)

They are other stacks' working trees. **Only facts about the mocks cross into these repos**: how
SiVa/SiGa call a mock, which endpoints, test accounts and certificates they expect. Nothing from
the client labs (`siva-lab`, `siga-lab`) or from `deploy/` goes into any repository here: no
hostnames, charts, configuration or wording. Client facts, if they must be written down at all,
go to `/workspace/notes`.

### Private notes: the SLSA plan and its reference documents

`/workspace/notes` is the stack's private working notes: outside this repository, never
published, and not there for a reader of the public repository.

- `/workspace/notes/slsa-plan.md`: the plan for build provenance, SBOM and source attestations
  across the repositories; read it before touching a publishing workflow.
- `/workspace/notes/reference/standards/`: whole copies of what the plan cites (SLSA v1.2 and
  its drafts, GitHub's artifact attestations, the source-track tooling, Renovate's datasources,
  the homelab's own documents), index in its README with a "Not held" list. Written by
  `devbox run standards-fetch` (`scripts/standards-fetch.sh`): files of public GitHub
  repositories, read with `gh api` at a commit. A new source is a row in its `sources` table.
  Notes only, never a repository. Cite as `<set>/<file>` with the heading.
