---
name: maintain
description: >
  Maintenance pass over one of the stack's repositories (mobile-id-mock unless another is
  named): find where it stands against where it should stand (merges that were never released,
  a closed publishing gate, red or missing runs, dependency updates nobody proposes or that
  merged unread or stay red, findings in the published image, dates that ran out, documents that say what is no longer true), fix
  what an agent may fix by pull request, and bring the owner the rest as a short list of
  commands and questions. Use on "maintain", "what state is the mock in", "fix the problems",
  or when a repository has been left alone for a while.
argument-hint: "[repository directory under /workspace] (default: mobile-id-mock)"
---

# maintain — find what has drifted, fix it, hand over the rest

A repository that nobody touches still changes: the service it mocks is redeployed,
dependencies get findings, dates pass, a gate closes and stays closed. This pass looks at
`$ARGUMENTS` (mobile-id-mock when empty) from the outside in and leaves it either fixed or
waiting on one named person's step.

## Rules

- **The repository's own `AGENTS.md` wins.** Read it first, every time, with
  `org-github/AGENTS.md` and `org-github/NEXT.md`. What it says a person does, a person does:
  the pass prepares that step and never takes it.
- **Evidence, not documents.** State is read from the remote, the runs, the registry. A green
  run is not a release, a merged pull request is not a published version, and a file that says
  "never done" is a claim to check, not a fact.
- **Fix the cause when the same thing will come back.** A problem that recurs on a schedule
  (a weekly check, a date, a redeploy on somebody else's side) gets a proposal that removes the
  recurrence, beside the fix for today.
- **One concern, one pull request**, from the default branch, with the repository's gate green
  (`devbox run ci` there). A gate that is red before the change is a finding of its own and is
  fixed first.
- **Never loosen a check to make something pass**, and never widen what a token, a workflow or
  an ignore list allows. If that looks like the fix, it is the owner's question.
- **A merge to a default branch can be a release** (mobile-id-mock: every one). Say in the
  pull request what its merge publishes, and put changes that belong together in one.
- **The owner's list is short**: at most five items, each a command to copy or a question with
  a recommendation. Everything else the pass either did or left with a reason.

## The pass

1. **Inventory.** From the lab directory: `devbox run repo-state <repository>`. Every line that
   starts with `!` is a finding until shown otherwise. Read the log of whatever it points at
   (`devbox run -- gh run view <id> -R <owner>/<repo> --log`) before concluding anything.
2. **What needs a build**, delegated to a subagent, with the repository's hard rules in its
   brief word for word:
   - the gate on the default branch, in a clean checkout: it can go red by time alone (a tool
     that `devbox.lock` does not hold, a date, a new rule of a linter);
   - the scan of the newest *published* version with today's database, by the repository's own
     scan script, where it has one;
   - where no bot proposes updates: what one would propose (`renovate --platform=local`), with
     lookups that failed kept apart from "up to date".
3. **The updates that merged unread.** Where a bot's pull requests merge by themselves
   (mobile-id-mock: all of them, and each is a published version), nobody has read them, and
   this step is the reading. Which ones are read is kept on GitHub, on the pull request
   itself, so that everybody's pass sees the same and nobody reads one twice: the label `read`
   says it was read, and a comment says what the reading came to. The inventory lists the
   merged ones without that label. For each, `major`, `sk-client` and `security` first:
   `devbox run -- gh pr view <n> -R <owner>/<repo> --json title,body,files,mergeCommit,comments`.
   A comment of an earlier pass that got part of the way is where this one goes on. Renovate's body carries the release notes of every version
   the update crossed; where it carries none, find the dependency's changelog, and say so when
   there is none to find. What that text is held against is the repository's code, not the
   green checks:
   - **breaking or behaviour-changing** for something the code uses (grep for the API, the
     option, the default that changed): a finding, FIX by an adaptation, or by a revert when
     the adaptation is not bounded;
   - **what a consumer of the repository meets** (a changed answer, a changed image user, port,
     chart value, a dropped platform): the version was published as a patch and should not have
     been. Raise the minor or major version now, as the repository's releasing document says;
   - **a deprecation or a migration the notes ask for** that the code has not made: FIX, or
     WATCH with the version that removes the old way;
   - **mobile-id-mock's `sk-client`**: what SK changed in the service. Whether the fixtures
     still say what DEMO answers is the scheduled check's to find, never a session's;
   - **the release of that merge**: the inventory's "published" section says whether it was
     published. A release that failed at the first run with a bumped action, BuildKit or tool
     is this update's doing: revert it or repair it, by pull request.

   A pull request of the bot that the inventory marks red, or green and unmerged for days, is
   read the same way: red is usually an adaptation the update needs (in a pull request of its
   own from the default branch, never a push to `renovate/*`), or a version that must be held
   back (`allowedVersions` in `renovate.json`, with the reason in the rule). Closing it settles
   nothing: the next version opens another.

   Each pull request is closed off by itself, as soon as it is read, not at the end of the
   pass. First the comment, then the label: a pass that is interrupted between the two leaves
   a comment the next one finds, never a label without a reason.
   - The comment, one a pull request, short and for a stranger (the repository is public):
     which versions' notes were read and where they were, what in them touches this
     repository and what does not, and what was done about it: "nothing to do", or the pull
     request or issue opened, by number. Notes that could not be found are said so. No client
     fact, nothing from the read-only views.
     `devbox run -- gh pr comment <n> -R <owner>/<repo> --body-file <file>`
   - The label: `devbox run -- gh api -X POST repos/<owner>/<repo>/issues/<n>/labels -f 'labels[]=read'`
     (this call makes the label when the repository has none of that name; `gh pr edit
     --add-label` does not).
   - Not read to the end (no notes, a question only the owner can answer): the comment says
     how far it got and what is missing, and the label is not put.
   A red or stuck open pull request gets its comment too, with what it needs, and no label.
   Before commenting, look at the comments again: somebody else's pass may have got there
   in the meantime, and a second verdict is added only where it differs.
4. **Documents against the facts.** Grep the repository's markdown for claims of state
   ("never", "not yet", "no release", "once …", "until") and hold each against what steps 1 and
   2 showed. A sentence that has become false is a finding; so is a row in
   `org-github/ROADMAP.md` or a line in `NEXT.md`.
5. **Classify every finding** into exactly one:
   - FIX: bounded, decided, an agent's to do. Do it, by pull request.
   - PREPARE: the last step is a person's (a harvest, a merge, a workflow file to push, an
     apply, an App to install, an issue only a person closes). Do everything before that step,
     then give the command or the click, and what to check afterwards.
   - DECIDE: a judgement the repository's rules do not settle. One question, one
     recommendation, what each answer costs.
   - WATCH: true and not yet a problem. Say the date or the event that makes it one.
   - NOT A PROBLEM: looked at, with the reason in one line.
6. **Walk the chain.** Findings cause each other: a closed gate explains unreleased merges, a
   missing bot explains scan findings. Report the cause once, with what it holds up under it,
   and order the owner's list so that each step unblocks the next.
7. **Leave the state true** in the same changes: the repository's documents,
   `org-github/NEXT.md` and `ROADMAP.md` (by pull request there), and
   `/workspace/notes/pickup.md` for what waits on the human.
8. **Report**: the findings by class, the pull requests opened, the owner's list. Push commands
   as `push-where` says for that repository, never from memory.

## What the pass has learned to look for

| Sign | What it usually is |
|---|---|
| `publish` is green and the registry has no new version | a gate before publishing refused; the release job's log says which |
| An open `sk-drift` issue | DEMO answers differently in the cases the issue names; publishing is closed until a person has dealt with it. Read which cases: a new version line alone is no drift (the mock's ADR 0015). An agent never calls DEMO |
| An issue that closed at a merge nobody meant to close it with | "closes #n", "fixes #n" or "resolves #n" in the pull request's text, in any sentence. Write "#n is closed by a person" where an issue only a person may close is named |
| A bot's pull request green and open for days | what merges it is missing: the reviewer App's approval (its secrets, its installation, the job `approve` of `org-github`'s `renovate.yml`), auto-merge on the repository, or a branch that is behind and waits for Renovate's next run: GitHub starts the hourly schedule a few times a day, and one update merges per run |
| A run red in the build with `429` or a failed download, while many runs started together | a registry or a file host limiting GitHub's runners, not the change. A pull request's check: Renovate's next rebuild runs it again. A `publish` run: nothing was published, and the next merge's release holds the change; if no merge follows, `main` stays unreleased (a re-run publishes nothing in mobile-id-mock) |
| A bot's pull request with a version and nothing else changed, red | Renovate was not allowed the command that writes the rest (`RENOVATE_ALLOWED_COMMANDS`, `RENOVATE_ALLOWED_UNSAFE_EXECUTIONS` in `org-github`'s `renovate.yml`) |
| No pull request from a bot | the App is not installed, or its workflow in `org-github` does not run: `NEXT.md`, "Needs an organisation owner" |
| A local checkout on a branch the remote no longer has | merged and deleted; switch to the default branch before judging anything |

A row is added when a pass finds a cause that will be met again.
