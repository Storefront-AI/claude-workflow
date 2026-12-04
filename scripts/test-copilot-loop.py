#!/usr/bin/env python3
"""Cases for copilot-loop.py, which carries a ready PR from Copilot's first pass to its next review.

Two Seams. `next_step` is the decision: a merge-gate snapshot in, an action
out. `watch` is the loop around it, run against a stand-in for GitHub and the
clock, so a case sees which steps were taken, when, and how often.

Each snapshot starts from one moment: /review-pr marked the PR ready on OLD,
Copilot made its first pass on OLD, and the Auto-fix session pushed HEAD and
answered every thread. A case changes the one thing it is about.
"""

import copy
import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

_spec = importlib.util.spec_from_file_location("copilot_loop", HERE / "copilot-loop.py")
loop = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(loop)

HEAD = "c0ffee2c0ffee2c0ffee2c0ffee2c0ffee2c0ffe"
OLD = "beef001beef001beef001beef001beef001beef0"
NEWER = "d00d003d00d003d00d003d00d003d00d003d00d0"
COPILOT = "copilot-pull-request-reviewer[bot]"


def summary(outcome, head):
    return "\n".join([
        f"## /review-pr — {outcome}", "", f"Head: `{head[:7]}`",
        "Reviewer: `code-review` — approved, 0 Critical, 0 High",
        "Security: `claude (default)` — 0 High, 0 Medium, 0 Low",
        "Copilot: requested by /review-pr", "", "### Outcome", "Marked ready.",
    ])


def a_pass(commit, at):
    return {"author": COPILOT, "state": "COMMENTED", "commit_id": commit, "submitted_at": at}


def a_thread(author="Copilot", resolved=True):
    return {"id": "T1", "author": author, "resolved": resolved, "path": "a.py", "line": 1, "url": "u"}


BASE = {
    "pull": {"state": "open", "draft": False, "merged": False},
    "head_sha": HEAD,
    "head_committed_at": "2026-11-01T10:30:00Z",
    "reviews": [a_pass(OLD, "2026-11-01T10:20:00Z")],
    "threads": [a_thread()],
    "checks": [{"name": "validate", "status": "completed", "conclusion": "success"}],
    "timeline": [{"event": "review_requested", "requested_reviewer": "Copilot", "actor": "me",
                  "created_at": "2026-11-01T10:15:00Z"}],
    "comments": [{"author": "me", "body": summary("Ready", OLD), "created_at": "2026-11-01T10:14:00Z"}],
}


def snapshot(**changes):
    snap = copy.deepcopy(BASE)
    pull = changes.pop("pull", {})
    snap.update(changes)
    snap["pull"].update(pull)
    return snap


def reviewed_on_head(**changes):
    """The loop's review ran: a Ready summary names HEAD."""
    return snapshot(comments=[{"author": "me", "body": summary("Ready", HEAD),
                               "created_at": "2026-11-01T11:00:00Z"}], **changes)


def step(snap, **kw):
    return loop.next_step(snap, **kw)[0]


def is_(actual, expected, what="action"):
    return actual == expected, f"{what} is {actual!r}, expected {expected!r}"


# ---------------------------------------------------------------- next_step

def test_a_merged_pr_ends_the_loop():
    """a merged PR ends the loop"""
    return is_(step(snapshot(pull={"merged": True, "state": "closed"})), "exit")


def test_a_closed_pr_ends_the_loop():
    """a closed PR ends the loop"""
    return is_(step(snapshot(pull={"state": "closed"})), "exit")


def test_a_draft_is_left_to_its_review_round():
    """a draft PR is left to its review round"""
    return is_(step(snapshot(pull={"draft": True})), "idle")


def test_answered_auto_fix_push_asks_for_the_next_pass():
    """once Auto-fix has pushed and answered every thread, Copilot is asked for the next pass"""
    return is_(step(snapshot()), "request")


def test_a_pass_on_its_way_holds_everything():
    """a Copilot pass already on its way is waited for, not asked for again"""
    timeline = BASE["timeline"] + [{"event": "review_requested", "requested_reviewer": "Copilot",
                                    "actor": "me", "created_at": "2026-11-01T10:31:00Z"}]
    return is_(step(snapshot(timeline=timeline)), "wait")


def test_an_unanswered_copilot_thread_holds_everything():
    """a Copilot thread Auto-fix has not answered yet means it is still at work"""
    return is_(step(snapshot(threads=[a_thread(resolved=False)])), "wait")


def test_a_running_check_holds_everything():
    """a check still running after the push is waited for"""
    return is_(step(snapshot(checks=[{"name": "validate", "status": "in_progress", "conclusion": None}])), "wait")


def test_a_human_thread_never_holds():
    """a person's thread stays open by design, so it never holds the loop"""
    return is_(step(snapshot(threads=[a_thread(author="founder", resolved=False)])), "request")


def test_a_failing_check_never_holds():
    """a failing check is the merge gate's to report, not a reason to wait"""
    return is_(step(snapshot(checks=[{"name": "validate", "status": "completed", "conclusion": "failure"}])),
               "request")


def test_a_quiet_head_is_settled_whatever_is_open():
    """a head unchanged for half an hour is settled even with a thread still waiting for the founder"""
    return is_(step(snapshot(threads=[a_thread(resolved=False)]), quiet=True), "request")


def test_a_request_already_made_falls_through_to_the_review():
    """once the request for a head is spent, the head is reviewed rather than asked for again"""
    return is_(step(snapshot(), done={("request", HEAD)}), "review")


def test_the_pass_cap_sends_the_head_to_review():
    """with three passes made, Copilot is not asked for a fourth and the head goes to review"""
    reviews = [a_pass(OLD, "2026-11-01T10:20:00Z"), a_pass(OLD, "2026-11-01T10:24:00Z"),
               a_pass(OLD, "2026-11-01T10:28:00Z")]
    return is_(step(snapshot(reviews=reviews)), "review")


def test_copilot_done_on_the_head_sends_it_to_review():
    """Copilot's pass on the head with nothing open means the head goes to review"""
    reviews = BASE["reviews"] + [a_pass(HEAD, "2026-11-01T10:40:00Z")]
    return is_(step(snapshot(reviews=reviews)), "review")


def test_a_repo_where_copilot_never_ran_is_still_reviewed():
    """with no Copilot pass at all, a new head is reviewed and Copilot is never asked"""
    return is_(step(snapshot(reviews=[], timeline=[])), "review")


def test_a_review_already_started_is_not_started_again():
    """the review of a head is started once, even while its summary is not yet posted"""
    return is_(step(snapshot(reviews=[]), done={("review", HEAD)}), "idle")


def test_a_reviewed_quiet_pr_is_idle():
    """a head the latest summary names, with Copilot done, leaves nothing to do"""
    reviews = BASE["reviews"] + [a_pass(HEAD, "2026-11-01T10:40:00Z")]
    return is_(step(reviewed_on_head(reviews=reviews)), "idle")


# ---------------------------------------------------------------- watch

class Fake:
    """GitHub and the clock, scripted. Each poll takes the next snapshot; the last one repeats."""

    def __init__(self, *snaps, busy=()):
        self.snaps, self.busy_for = list(snaps), list(busy)
        self.clock, self.polls, self.taken, self.lines, self.sleeps = 0.0, 0, [], [], []

    def snapshot(self):
        snap = self.snaps[min(self.polls, len(self.snaps) - 1)]
        self.polls += 1
        if isinstance(snap, Exception):
            raise snap
        return snap

    def busy(self):
        return self.busy_for.pop(0) if self.busy_for else []

    def request(self):
        self.taken.append(("request", self.polls))
        return "asked"

    def review(self):
        self.taken.append(("review", self.polls))
        return "started"

    def now(self):
        return self.clock

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.clock += seconds

    def log(self, line):
        self.lines.append(line)


def run(fake, polls):
    loop.watch(fake, lifetime=polls * loop.POLL_ACTIVE - 1)
    return fake


def test_a_step_is_taken_only_when_two_polls_in_a_row_agree():
    """a step seen once is not taken; the second poll on the same head takes it"""
    once, twice = run(Fake(snapshot()), polls=1), run(Fake(snapshot()), polls=2)
    return (once.taken == [] and twice.taken == [("request", 2)],
            f"after one poll {once.taken}, after two {twice.taken}")


def test_a_step_is_taken_once_per_head():
    """a request already made for a head is not repeated on later polls"""
    fake = run(Fake(snapshot()), polls=6)
    return is_([t for t in fake.taken if t[0] == "request"], [("request", 2)], "requests")


def test_a_head_that_moves_between_polls_starts_the_count_again():
    """a push between two polls means the step is seen again on the new head before it is taken"""
    moved = snapshot(head_sha=NEWER)
    fake = run(Fake(snapshot(), moved, moved), polls=3)
    return is_(fake.taken, [("request", 3)], "taken")


def test_a_busy_session_in_the_checkout_holds_the_review():
    """a review round already working in the checkout is waited out, then the review starts once"""
    fake = run(Fake(snapshot(reviews=[], timeline=[]), busy=[["abcd1234"], ["abcd1234"]]), polls=6)
    return is_(fake.taken, [("review", 4)], "taken")


def test_a_failed_read_does_not_end_the_loop():
    """a poll that cannot read the PR is logged once and the loop goes on"""
    error = OSError("network is down")
    fake = run(Fake(snapshot(), error, error, snapshot()), polls=6)
    failures = [line for line in fake.lines if "network is down" in line]
    return (fake.taken == [("request", 5)] and len(failures) == 1,
            f"taken {fake.taken}, failure lines {failures}")


def test_a_merge_ends_the_loop():
    """the loop exits on the first poll that sees the PR merged"""
    fake = Fake(snapshot(), snapshot(pull={"merged": True, "state": "closed"}))
    code = loop.watch(fake, lifetime=10 ** 9)
    return code == 0 and fake.polls == 2, f"exit {code} after {fake.polls} polls"


def test_an_idle_pr_is_polled_slowly():
    """with nothing to do the loop polls every five minutes, not every minute"""
    reviews = BASE["reviews"] + [a_pass(HEAD, "2026-11-01T10:40:00Z")]
    fake = run(Fake(reviewed_on_head(reviews=reviews)), polls=10)
    return is_(set(fake.sleeps), {loop.POLL_IDLE}, "sleeps")


def test_a_stuck_check_holds_the_review_for_half_an_hour_only():
    """a check that never finishes holds the head until it has been still for SETTLE_AFTER"""
    stuck = snapshot(reviews=[], timeline=[],
                     checks=[{"name": "deploy", "status": "queued", "conclusion": None}])
    fake = run(Fake(stuck), polls=40)
    when = [polls for action, polls in fake.taken if action == "review"]
    settled = loop.SETTLE_AFTER // loop.POLL_ACTIVE
    return (len(when) == 1 and settled < when[0] <= settled + 3,
            f"review at poll {when}, settles after poll {settled}")


def test_a_long_pass_on_one_head_is_not_cut_short():
    """the half hour counts from the last change, so checks, a pass and Auto-fix's answers on one head all finish"""
    running = snapshot(checks=[{"name": "validate", "status": "in_progress", "conclusion": None}])
    pending = snapshot(timeline=BASE["timeline"] + [{"event": "review_requested", "requested_reviewer": "Copilot",
                                                     "actor": "me", "created_at": "2026-11-01T10:31:00Z"}])
    on_head = BASE["reviews"] + [a_pass(HEAD, "2026-11-01T10:40:00Z")]
    answering = snapshot(reviews=on_head, threads=[a_thread(resolved=False)])
    answered = snapshot(reviews=on_head)
    fake = run(Fake(*[running] * 20, snapshot(), snapshot(), *[pending] * 8, *[answering] * 15, answered), polls=50)
    return is_(fake.taken, [("request", 22), ("review", 47)], "taken")


def test_the_loop_ends_after_its_lifetime():
    """the loop exits when its lifetime is over, on an open PR it would otherwise watch forever"""
    fake = Fake(reviewed_on_head(reviews=BASE["reviews"] + [a_pass(HEAD, "2026-11-01T10:40:00Z")]))
    code = loop.watch(fake, lifetime=3 * loop.POLL_IDLE)
    return code == 0 and fake.polls == 3, f"exit {code} after {fake.polls} polls"


def main():
    cases = [v for k, v in globals().items() if k.startswith("test_")]
    failed = 0
    for case in cases:
        try:
            ok, why = case()
        except Exception as exc:  # a crash is a failed case, not a crashed suite
            ok, why = False, f"raised {exc!r}"
        print(f"  {'ok ' if ok else 'BAD'}  {case.__doc__.strip()}" + ("" if ok else f": {why}"))
        failed += not ok
    if failed:
        print(f"✘ {failed} of {len(cases)} copilot-loop cases failed")
        return 1
    print(f"✔ {len(cases)} copilot-loop cases behave as specified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
