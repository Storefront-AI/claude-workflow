# Slice workflow

The vocabulary of the spec-to-merge loop this plugin runs: one spec per feature, kept in its tracker issue, cut into slices that parallel sessions build in their own worktrees and land as reviewed PRs.

## Language

**Spec**:
The document describing one feature's behaviour, from problem through criteria to how the whole thing is verified. It is the body of its Spec issue, and stays true to the code after the feature ships.
_Avoid_: PRD, plan, tracker issue

**Spec issue**:
The tracker issue whose body is the Spec: it carries the labels, the assignment, and the closing references, and holds the Spec's Slices as its sub-issues.
_Avoid_: parent issue, PRD issue, tracker issue

**Slice**:
One vertical cut through every layer of a feature, tracked as one issue, built in one session, landed as one PR.
_Avoid_: ticket, task, child issue, slice issue

**Criterion**:
One Given/When/Then line in a Spec, carrying an id, that resolves to pass or fail. EARS form ("WHEN ... THE SYSTEM SHALL ...") is used for constraints that are not user behaviour.
_Avoid_: AC, acceptance criterion, requirement, user story

**Seam**:
The public boundary a test observes behaviour at, agreed before any test is written.
_Avoid_: interface under test, test boundary

**Critique**:
The findings a second model returns on a Spec before any Slice is dispatched: ambiguities, missing edge cases, decisions an agent would make silently, and criteria that do not resolve to pass or fail.
_Avoid_: review, red team, analysis

**Verification**:
The Spec's end-to-end proof that the whole feature works, run or walked through after the last Slice lands. Distinct from a Criterion, which proves one behaviour.
_Avoid_: smoke test, QA, acceptance test

**Scene**:
One screen of an application served locally from the code under review, reached at a path and, where it needs a state, by the steps that bring it there. A repository may render Scenes from fixtures; nothing requires it to.
_Avoid_: story, demo page, fixture page

**Frame**:
The image of a Scene a pull request changes, captured from its head (after) and from its merge base (before), and named after the `[manual]` Criterion it proves, or `screen` when none names it. Stands to a manual Criterion as a test stands to an automated one.
_Avoid_: screenshot, capture, visual

**Infrastructure request**:
A request raised on the tracker of the team that owns some infrastructure, for a change to it that this repository's work needs, such as a column, a policy, a setting or a secret. Never a Slice: it is the owning team's to plan and build.
_Avoid_: ticket, infra PR, ops task

**Copilot pass**:
One GitHub Copilot code review of one head commit, recognised by the commit it reviewed. A PR is clean when its latest Copilot pass covers the head commit, no review thread is unresolved, and CI is green. Copilot only ever comments, so a pass is never an approval.
_Avoid_: Copilot approval, Copilot review round

**Auto-fix session**:
The cloud Claude Code session that watches one PR once `/review-pr` has marked it ready, and answers each Copilot pass, review comment and failing check by pushing a fix or replying with a reason. Copilot is the only reviewer that sees its commits, so a merge needs a `/review-pr` summary that names the head being merged.
_Avoid_: autofix bot, cloud reviewer, watcher

**Copilot loop**:
The local process `/review-pr` starts when it marks a PR ready, one per PR, which holds no model. Each time the Auto-fix session has answered a Copilot pass and pushed, it asks Copilot for the next, up to three; once Copilot is done with a head no `/review-pr` summary names, it starts a review round. It ends when the PR is merged or closed.
_Avoid_: watcher, poller, daemon, babysitter

**Review round**:
One fix of what the latest `/review-pr` summary blocked on, one push, and one review of the result, run by `/review-round` in a background session of its own. The PR carries everything between rounds, so no round holds the history of the session that built the Slice. A PR gets at most three rounds after its last `Ready` summary before a person decides.
_Avoid_: review loop, retry, fix pass

**Port block**:
The ten ports one Slice owns while its session runs, derived from its issue number so that parallel Slices never contend for one.
_Avoid_: port range, port offset
