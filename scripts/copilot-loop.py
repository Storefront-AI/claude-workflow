#!/usr/bin/env python3
"""Ask Copilot for each later pass on a ready PR, then start a review round once Copilot is done.

Usage:
  copilot-loop.py --pr {n} --repo {owner/name} --top {checkout}   run until the PR is merged or closed
  copilot-loop.py --pr {n} [--repo {owner/name}] --once           print the next step and exit

review-pr.py starts this, detached, when it marks a PR ready, and starts no
second one for the same PR. The Auto-fix session then answers Copilot in the
cloud and pushes its fixes. It cannot ask Copilot for another pass, and its
commits are seen by no reviewer but Copilot, so each of those steps would
otherwise wait for a person. This script takes both, and nothing else:

  request  Copilot's latest pass is on an older commit than the head, the
           Auto-fix session has finished answering it, and fewer than
           PASS_CAP passes have run: ask Copilot for the next one. A ruleset
           that reviews on push has asked already, which shows here as a pass
           on its way, so nothing is asked twice.
  review   Copilot is done with the head (its pass is on it, the cap is
           reached, or it never ran) and no /review-pr summary names it:
           start /review-round in a background session in the checkout.

Copilot's passes come first, so the code and security reviewers read every
Auto-fix commit once, at the end, rather than once per pass.

Nothing is decided while work is in flight: a Copilot pass on its way, a
Copilot thread with no answer yet, or a check still running. That is how the
loop knows the Auto-fix session has finished with a pass, without depending on
a comment it may not post. Once nothing has changed for SETTLE_AFTER (not the
head, not Copilot's passes, not what is in flight), the head counts as settled
whatever is still open, so a stuck check or a thread waiting for the founder
holds the review for half an hour, not for good. Each step must be seen on two
polls in a row on the same head, and is taken at most once per head, even when
it fails: a launch that cannot be read back is never repeated.

It acts only on a ready PR, since a draft belongs to its review round. It exits
when the PR is merged or closed, or after LIFETIME. It writes one line per
change of mind, to the log review-pr.py names.
"""

import argparse
import importlib.util
import json
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


review_pr = _load("review_pr", "review-pr.py")
merge_gate = review_pr.merge_gate
clean_predicate = merge_gate.clean_predicate

PASS_CAP = review_pr.PASS_CAP
POLL_ACTIVE = 60
POLL_IDLE = 300
SETTLE_AFTER = 30 * 60
LIFETIME = 7 * 24 * 3600
IN_FLIGHT = {"copilot-pass-pending", "unresolved-copilot-thread", "pending-check"}


def in_flight(snap):
    """Work under way on the PR: a Copilot pass on its way, a Copilot thread with no answer, a running check."""
    return [r for r in clean_predicate.judge(snap)["reasons"] if r["kind"] in IN_FLIGHT]


def progress(snap):
    """What has to stay the same for SETTLE_AFTER before work in flight stops holding the head."""
    return (snap["head_sha"], len(clean_predicate.copilot_passes(snap["reviews"])),
            sorted(json.dumps(r, sort_keys=True) for r in in_flight(snap)))


def next_step(snap, done=frozenset(), quiet=False):
    """(action, why) for a merge-gate snapshot: exit, idle, wait, request or review.

    done holds the (action, head) pairs already taken. quiet says nothing has
    changed for SETTLE_AFTER, so work still in flight no longer holds the head.
    idle and wait both do nothing; idle is polled less often.
    """
    pull = snap["pull"]
    if pull["merged"]:
        return "exit", "the PR is merged"
    if pull["state"] != "open":
        return "exit", "the PR is closed"
    if pull["draft"]:
        return "idle", "the PR is a draft, which its review round owns"
    head = snap["head_sha"]
    verdict = merge_gate.judge(snap)
    held = sorted({r["kind"] for r in in_flight(snap)})
    if held and not quiet:
        return "wait", f"{head[:7]}: {', '.join(held)}"
    passes = clean_predicate.copilot_passes(snap["reviews"])
    if (passes and passes[-1]["commit_id"] != head and len(passes) < PASS_CAP
            and ("request", head) not in done):
        return "request", f"{head[:7]}: Copilot pass {len(passes) + 1} of {PASS_CAP}"
    if verdict["reviewed"]["state"] == "stale" and ("review", head) not in done:
        return "review", f"{head[:7]}: no /review-pr summary names it"
    return "idle", f"{head[:7]}: nothing to do"


class GitHub:
    """Everything the loop does outside itself, so a test can stand in for it."""

    def __init__(self, repo, pr, top):
        self.repo, self.pr, self.top = repo, pr, top

    def snapshot(self):
        return merge_gate.gather(self.repo, self.pr)

    def busy(self):
        """Sessions busy in the checkout. A list that cannot be read counts as busy."""
        try:
            proc = subprocess.run(["claude", "agents", "--json"], capture_output=True, text=True, timeout=60)
            agents = json.loads(proc.stdout)
        except (subprocess.SubprocessError, OSError, ValueError) as exc:
            return [f"`claude agents --json` could not be read: {exc}"]
        top = Path(self.top).resolve()
        return [
            a.get("id") or a.get("sessionId") for a in agents
            if a.get("status") == "busy" and a.get("cwd") and Path(a["cwd"]).resolve() == top
        ]

    def request(self):
        try:
            why = review_pr.request_copilot(self.repo, self.pr)
        except (review_pr.Stop, subprocess.SubprocessError, OSError, ValueError) as exc:
            why = str(exc)
        return "asked Copilot for a pass" if why is None else f"the Copilot request did not take: {why}"

    def review(self):
        # A background session has nobody to answer a permission prompt, as
        # /review-round's own launch of the next round says.
        try:
            proc = subprocess.run(
                ["claude", "--bg", "--dangerously-skip-permissions", f"/review-round {self.pr}"],
                cwd=self.top, capture_output=True, text=True, timeout=120,
            )
        except (subprocess.SubprocessError, OSError) as exc:
            return f"/review-round did not start: {exc}"
        m = re.search(r"backgrounded\s*·\s*(\S+)", proc.stdout + proc.stderr)
        if m:
            return f"started /review-round {self.pr} in session {m.group(1)}"
        tail = (proc.stdout + proc.stderr).strip().splitlines()[-1:] or ["no output"]
        return f"/review-round did not start: {tail[0][:200]}"

    now = staticmethod(time.time)
    sleep = staticmethod(time.sleep)

    def log(self, line):
        print(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {line}", flush=True)


def watch(io, lifetime=LIFETIME):
    started = io.now()
    done, proposed, last = set(), None, None
    seen, since = None, None
    while io.now() - started < lifetime:
        try:
            snap = io.snapshot()
        except (subprocess.SubprocessError, OSError, ValueError, KeyError) as exc:
            line = f"wait — the PR could not be read: {str(exc)[:300]}"
            if line != last:
                io.log(line)
                last = line
            proposed = None
            io.sleep(POLL_ACTIVE)
            continue
        # Measured from the last change, not from the push: checks, a pass and
        # Auto-fix's answers to it can together outlast SETTLE_AFTER on one head.
        if progress(snap) != seen:
            seen, since = progress(snap), io.now()
        head = snap["head_sha"]
        action, why = next_step(snap, done, quiet=io.now() - since >= SETTLE_AFTER)
        acting = action in ("request", "review") and proposed == (action, head)
        if acting and action == "review":
            busy = io.busy()
            if busy:
                acting, why = False, f"{why}; waiting for {', '.join(busy)}, busy in the checkout"
        line = f"{action} — {why}"
        if line != last:
            io.log(line)
            last = line
        if action == "exit":
            return 0
        if acting:
            done.add((action, head))
            io.log(io.request() if action == "request" else io.review())
            proposed = None
        elif action in ("request", "review"):
            proposed = (action, head)
        else:
            proposed = None
        io.sleep(POLL_IDLE if action == "idle" else POLL_ACTIVE)
    io.log(f"exit — {lifetime // 86400} days have passed; a later head needs /review-round by hand")
    return 0


def main(argv):
    p = argparse.ArgumentParser(prog="copilot-loop.py")
    p.add_argument("--pr", type=int, required=True)
    p.add_argument("--repo")
    p.add_argument("--top")
    p.add_argument("--once", action="store_true")
    args = p.parse_args(argv)
    if args.once:
        try:
            snap = merge_gate.gather(args.repo, args.pr)
        except (subprocess.SubprocessError, OSError, ValueError, KeyError) as exc:
            print(f"✘ the PR could not be read: {exc}", file=sys.stderr)
            return 2
        action, why = next_step(snap)
        print(json.dumps({"action": action, "why": why}))
        return 0
    if not (args.repo and args.top):
        p.error("--repo and --top are required unless --once")
    io = GitHub(args.repo, args.pr, args.top)
    io.log(f"watching {args.repo}#{args.pr} from {args.top}")
    return watch(io)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
