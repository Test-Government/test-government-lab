# test-government-lab

The Test-Government test doubles for Estonian eID, deployed together on one Kubernetes cluster
and checked end to end: the Mobile-ID mock, the Smart-ID v2 and v3 mocks, the test PKI and the
trust list server, as one Helm chart with one smoke test.

It is the place where a change in one of them is run against the others before it is merged,
and a worked example of how the five fit together: which one calls which, on which ports, with
which certificates.

- `charts/test-government-lab`: the chart. Its dependencies are the five components' own
  charts, taken from their checkouts beside this directory.
- `scripts/`: lint, build, push, and `smoke.py`, which reads health, the failure accounts, the
  PKI's endpoints, the trust lists and the metrics of all five, and with `--ok-flow` signs and
  checks the chain, OCSP and the certificate profiles.
- `devbox.json`: the toolchain, and the loop (`devbox run lint`, `devbox run push`,
  `devbox run sync`, `devbox run smoke`). `devbox run ci` is the gate CI runs.

**What it needs to run.** The loop deploys through one particular setup: a local kind cluster
with Argo CD and a build sidecar, as [claude-jail-work](https://github.com/RasmusSoot/claude-jail-work)
provides for an agent session. `devbox run ci` needs neither a cluster nor the other
repositories; `devbox run lint` needs the five components' checkouts beside this directory.
`AGENTS.md` describes the setup and the rules an agent works under here (`CLAUDE.md` imports it).

Nothing here calls SK's DEMO service. Licence: MIT.
