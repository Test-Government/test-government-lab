#!/usr/bin/env python3
"""Where one of the stack's repositories stands, read from the real things and not from its
documents: the checkout, GitHub, the registry.

  devbox run repo-state                  mobile-id-mock
  devbox run repo-state SID-mock         the checkout ../SID-mock

A bot's merged pull requests are listed until one carries the label `read`: a maintenance
pass puts it there, with a comment that says what the reading came to, so the state of that
reading is on GitHub and the same for everybody who runs a pass.

It reads and reports; it changes nothing, here or on GitHub. The one thing it writes are
git's remote-tracking refs of the checkout (`git fetch --prune`), so that what it counts is
what the remote has. A line that starts with `!` is one a person or a maintenance pass should
look at; the rest is context. It exits 0 whatever it finds, and 2 when it could not look.

Needs `gh`, `git` and `crane` (devbox.json) and the session's read access to GitHub. The
image and the chart are looked for where the organisation publishes them:
ghcr.io/<owner>/<repository> and ghcr.io/<owner>/charts/<repository>.
"""
import datetime
import json
import pathlib
import re
import subprocess
import sys

lab = pathlib.Path(__file__).resolve().parent.parent
now = datetime.datetime.now(datetime.timezone.utc)
VERSION = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
# What a publishing job prints when it ends green without having published.
NOT_PUBLISHED = re.compile(r"Nothing was published|REFUSED|not released by this run")
# The label a maintenance pass puts on a bot's merged pull request it has read.
READ = "read"
UNTIL = re.compile(r"until (20\d\d-\d\d-\d\d)")


def run(*cmd, cwd=None):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


def head(title):
    print(f"\n== {title}")


def flag(text):
    print(f"! {text}")


def note(text):
    print(f"  {text}")


def age(stamp):
    then = datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    return (now - then).days


def gh_json(slug, *args):
    rc, out, err = run("gh", *args, "-R", slug)
    if rc != 0:
        flag(f"gh {' '.join(args[:2])}: {err.splitlines()[-1] if err else 'failed'}")
        return None
    return json.loads(out or "[]")


def checkout(repo):
    """Returns (slug, default branch, the remote's commit of it)."""
    head("checkout")
    rc, url, _ = run("git", "remote", "get-url", "origin", cwd=repo)
    if rc != 0:
        flag("no remote `origin`")
        return None, None, None
    slug = "/".join(url.removesuffix(".git").split("/")[-2:])
    rc, _, err = run("git", "fetch", "--prune", "--quiet", "origin", cwd=repo)
    if rc != 0:
        flag(f"git fetch failed, the counts below are of the last fetch: {err.splitlines()[-1] if err else ''}")
    _, ref, _ = run("git", "symbolic-ref", "--short", "refs/remotes/origin/HEAD", cwd=repo)
    default = ref.removeprefix("origin/") or "main"
    _, tip, _ = run("git", "rev-parse", f"origin/{default}", cwd=repo)
    _, branch, _ = run("git", "branch", "--show-current", cwd=repo)
    _, dirty, _ = run("git", "status", "--porcelain", cwd=repo)
    note(f"{slug}, default branch {default} at {tip[:7]}")
    if dirty:
        flag(f"{len(dirty.splitlines())} uncommitted paths on `{branch}`")
    _, behind, _ = run("git", "rev-list", "--count", f"HEAD..origin/{default}", cwd=repo)
    _, ahead, _ = run("git", "rev-list", "--count", f"origin/{default}..HEAD", cwd=repo)
    line = f"checked out `{branch or 'detached'}`: {behind} behind {default}, {ahead} ahead"
    (flag if branch != default or behind != "0" else note)(line)
    _, remote, _ = run("git", "for-each-ref", "--format=%(refname:lstrip=3)", "refs/remotes/origin", cwd=repo)
    _, local, _ = run("git", "for-each-ref", "--format=%(refname:short)", "refs/heads", cwd=repo)
    gone = [b for b in local.splitlines() if b not in remote.splitlines()]
    merged = []
    for b in gone:
        rc, _, _ = run("git", "merge-base", "--is-ancestor", b, f"origin/{default}", cwd=repo)
        merged.append(f"{b}{'' if rc == 0 else ' (has commits that are not in ' + default + ')'}")
    if merged:
        flag(f"{len(merged)} local branches that the remote does not have: {', '.join(merged)}")
    return slug, default, tip


def checks(pr):
    """red, running or green, from what reported on the pull request's head."""
    states = {(c.get("conclusion") or c.get("state") or c.get("status") or "").upper()
              for c in pr.get("statusCheckRollup") or []}
    if states & {"FAILURE", "ERROR", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE"}:
        return "red"
    if states & {"PENDING", "QUEUED", "IN_PROGRESS", "EXPECTED", ""}:
        return "running"
    return "green" if states else "no check"


def updates(slug):
    """A bot's pull requests: the open ones that do not move, and the merged ones nobody has read."""
    fields = "number,title,author,createdAt,labels,statusCheckRollup,reviewDecision,autoMergeRequest"
    for pr in gh_json(slug, "pr", "list", "--state", "open", "-L", "100", "--json", fields) or []:
        if not pr["author"].get("is_bot"):
            continue
        state, days = checks(pr), age(pr["createdAt"])
        merge = "auto-merge on" if pr.get("autoMergeRequest") else "auto-merge off"
        review = (pr.get("reviewDecision") or "no review needed").lower().replace("_", " ")
        line = f"#{pr['number']} {state}, {merge}, {review}, open {days} d: {pr['title']}"
        # Red does not merge by itself; green for two days is waiting for something that is not a check.
        (flag if state == "red" or (state == "green" and days >= 2) else note)(line)
    merged = gh_json(slug, "pr", "list", "--state", "merged", "-L", "200", "--search", f"-label:{READ}",
                     "--json", "number,title,author,mergedAt,labels")
    merged = sorted((pr for pr in merged or [] if pr["author"].get("is_bot")), key=lambda pr: pr["mergedAt"])
    if not merged:
        note(f"no merged pull request of a bot is without the label '{READ}'")
        return
    flag(f"{len(merged)} merged pull requests of a bot without the label '{READ}': nobody has read them "
         f"(gh pr view <n> --json body,comments has the update's release notes)")
    for pr in merged:
        labels = ",".join(label["name"] for label in pr["labels"] if label["name"] != "dependencies")
        note(f"  #{pr['number']} {pr['mergedAt'][:10]}{' [' + labels + ']' if labels else ''}: {pr['title']}")


def github(slug, default):
    head("pull requests and issues")
    prs = gh_json(slug, "pr", "list", "--state", "open", "--json", "number,title,author,isDraft,createdAt")
    for pr in prs or []:
        flag(f"#{pr['number']} {'draft ' if pr['isDraft'] else ''}open {age(pr['createdAt'])} d, "
             f"by {pr['author']['login']}: {pr['title']}")
    if prs == []:
        note("no open pull request")
    issues = gh_json(slug, "issue", "list", "--state", "open", "--json", "number,title,labels,createdAt")
    for issue in issues or []:
        labels = ",".join(label["name"] for label in issue["labels"]) or "no label"
        flag(f"#{issue['number']} [{labels}] open {age(issue['createdAt'])} d: {issue['title']}")
    if issues == []:
        note("no open issue")

    head("dependency updates")
    files = [f for f in ("renovate.json", ".github/renovate.json", ".github/dependabot.yml")
             if run("gh", "api", f"repos/{slug}/contents/{f}", "--silent")[0] == 0]
    note(f"configuration: {', '.join(files) or 'none'}")
    every = gh_json(slug, "pr", "list", "--state", "all", "-L", "200", "--json", "author,createdAt")
    bots = [pr for pr in every or [] if pr["author"].get("is_bot")]
    if bots:
        note(f"{len(bots)} pull requests from a bot, the newest {min(age(pr['createdAt']) for pr in bots)} d ago")
    elif every is not None:
        flag("no pull request from a bot among the last 200: nothing proposes updates")
    if bots:
        updates(slug)

    head(f"workflow runs on {default}")
    runs = gh_json(slug, "run", "list", "--branch", default, "-L", "80", "--json",
                   "databaseId,workflowName,conclusion,status,event,createdAt")
    newest = {}
    for r in runs or []:
        newest.setdefault(r["workflowName"], r)
    for name, r in sorted(newest.items()):
        line = f"{name}: {r['conclusion'] or r['status']}, {r['event']}, {age(r['createdAt'])} d ago (run {r['databaseId']})"
        # A run that has not ended is not a finding: it has no conclusion yet.
        (note if r["conclusion"] == "success" or r["status"] != "completed" else flag)(line)
        if re.search(r"publish|release", name, re.I) and r["conclusion"] == "success":
            _, log, _ = run("gh", "run", "view", str(r["databaseId"]), "-R", slug, "--log")
            said = {m.split("Z ", 1)[-1][:220] for m in log.splitlines() if NOT_PUBLISHED.search(m)}
            for text in sorted(said):
                flag(f"  green, and it says: {text}")


def registry(repo, slug, default, tip):
    head("published")
    owner, name = slug.lower().split("/")
    image = f"ghcr.io/{owner}/{name}"
    for what, where in (("image", image), ("chart", f"ghcr.io/{owner}/charts/{name}")):
        rc, tags, err = run("crane", "ls", where)
        if rc != 0:
            note(f"{what}: nothing readable at {where} ({err.splitlines()[-1][:120] if err else 'no answer'})")
            continue
        versions = sorted((t for t in tags.splitlines() if VERSION.match(t)),
                          key=lambda t: tuple(map(int, VERSION.match(t).groups())))
        note(f"{what}: {where}, {len(versions)} versions, the highest {versions[-1] if versions else 'none'}")
        if what != "image" or not versions:
            continue
        _, config, _ = run("crane", "config", "--platform", "linux/amd64", f"{where}:{versions[-1]}")
        labels = (json.loads(config).get("config", {}).get("Labels") or {}) if config else {}
        commit = labels.get("org.opencontainers.image.revision")
        created = labels.get("org.opencontainers.image.created")
        if not commit:
            flag(f"{versions[-1]} names no commit (label org.opencontainers.image.revision)")
            continue
        note(f"{versions[-1]} is commit {commit[:7]}" + (f", built {age(created)} d ago" if created else ""))
        rc, log, _ = run("git", "log", "--first-parent", "--format=%h %cs %s", f"{commit}..{tip}", cwd=repo)
        if rc != 0:
            flag(f"commit {commit[:7]} is not in the checkout: cannot count what came after it")
        elif log:
            flag(f"{len(log.splitlines())} changes on {default} after {versions[-1]} are in no published version:")
            for line in log.splitlines():
                note(f"  {line}")
        else:
            note(f"{default} is what {versions[-1]} was built from")


def dates(repo, default):
    head("dates written into files")
    _, hits, _ = run("git", "grep", "-nE", UNTIL.pattern.replace(r"\d", "[0-9]"), f"origin/{default}", cwd=repo)
    for hit in hits.splitlines():
        _, path, line, text = hit.split(":", 3)
        left = (datetime.date.fromisoformat(UNTIL.search(text).group(1)) - now.date()).days
        (flag if left <= 30 else note)(f"{path}:{line}: {left} d left: {text.strip()[:140]}")
    if not hits:
        note("none (`until YYYY-MM-DD`)")


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "mobile-id-mock"
    repo = lab.parent / name
    if not (repo / ".git").exists():
        print(f"repo-state: {repo} is no checkout", file=sys.stderr)
        sys.exit(2)
    print(f"repo-state of {name}, {now:%Y-%m-%d %H:%M} UTC")
    slug, default, tip = checkout(repo)
    if not slug:
        sys.exit(2)
    github(slug, default)
    registry(repo, slug, default, tip)
    dates(repo, default)


if __name__ == "__main__":
    main()
