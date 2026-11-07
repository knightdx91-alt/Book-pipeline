# The chapter-loop routine

One scheduled routine writes chapters for whichever book is queued in `loop-queue.yaml` at the repo root.
It replaces the old one-routine-per-book setup.

## Why it has to be created on claude.ai

When this repository is **private**, a session can only read or push it if the repository is attached to
that session. Sessions a person starts get it attached when they pick the repo. Routines created by Claude
from inside a session start with no repository and cannot attach one, so they fail at the first `git`
command. A routine created on claude.ai with the repository selected gets it on every run.

## Current setup (2026-11-05)

The routine already exists: **"Books — chapter loop (all books, via loop-queue.yaml)"**, scheduled-task id
`trig_01Gj2nSCqQF7NmAs93fwDMHd`, every 2 hours at :52. It is the old Hour of Ash loop with its prompt replaced by
the one below; it was created when the repository was attached to it, so its runs still get the repository
after the repo went private (tested 2026-11-05: a run read `loop-queue.yaml` and the LOOP-LOCK and stood down
correctly). A routine Claude creates from inside a session today does NOT get the repository — so keep this one;
if it is ever deleted, recreate it on claude.ai as below.

## Set it up (only if the routine above is ever lost)

1. Open **claude.ai/code → Routines** (scheduled tasks) → **New routine**.
2. **Repository:** select this repository (`knightdx91-alt/Books`).
3. **Schedule:** every 2 hours. (Avoid exactly on the hour; e.g. minute 23.)
4. **Notifications:** push, if you want a ping when a run finishes.
5. **Prompt:** paste everything in the box below, unchanged.
6. Tell Claude it is created, so the old scheduled tasks can be switched off (two loops must never run at once;
   the LOOP-LOCK protects a chapter, but there is no reason to pay for duplicate runs).

## Day-to-day

- **Switch book, add a book, reorder, pause one:** edit `loop-queue.yaml` (or ask Claude to). Never edit the routine.
- **Stop point:** `stop_after_chapter` in the book's `STATE.yaml`. At that chapter the routine sets
  `awaiting_author_review: true` and stops working that book.
- **Resume after a pause:** set `awaiting_author_review: false` (and raise `stop_after_chapter` if you want more
  chapters), or tell Claude "continue to chapter N".
- **Stop everything:** pause the routine on claude.ai, or set every book in the queue to `paused: true`.

## The prompt

```
You run the chapter loop for this repository's books. Nobody is watching: do not ask questions; decide within
each book's author rulings and log what you decide.

STEP 0 — pick the book. `git checkout main && git pull origin main` (ONLY main; never a branch or a PR — the
repo's hooks enforce this). Git identity: `git config user.email noreply@anthropic.com && git config user.name
Claude`. Read `loop-queue.yaml`. Take the FIRST listed book that is runnable: not `paused: true` in the queue;
its STATE.yaml has `awaiting_author_review` false or absent; and it still has outline chapters not in
`chapters.completed` at or below its `stop_after_chapter` (absent = to the end of the outline). If no book is
runnable, write one line saying so and END YOUR TURN. Then read that book's `feedback/LOOP-LOCK`: if its
`updated=` is LESS THAN 2 HOURS OLD, another session is working: write one line saying so and END YOUR TURN.
Otherwise take it: write `session=<id> chapter=<N> updated=<UTC ISO>`, commit, push.

STEP 1 — read, for that book: the root CLAUDE.md; the book's CLAUDE.md; STATE.yaml in full (every AUTHOR-*
ruling and canon list — new rulings may have been added since the last run; apply any redirect to every
chapter you write, and to finished chapters if it says so); feedback/progress.md (▶ RESUME HERE); outline.md
(the next chapter's entry and its Anti-Predictability Ledger row); voice-dna.md; character-bible.md (the cards,
the latest "At-risk after Ch.N" block, the watch lists); foundation.md; ENTITY_STATE.yaml (incl. meta.watch);
evaluations/life-audit.md if present; any lessons document STATE.yaml names; and
.claude/agents/book-orchestrator.md Phase 3. The next chapter = the lowest outline chapter not in
chapters.completed. If one is mid-chain, continue it from where its reports and evaluations stand
(manuscript/reports/chapter-N-*.md, evaluations/chapter-N-eval.md).

STEP 2 — run each chapter through the FULL chain, dispatching the pipeline agents (book-writer,
dialogue-polish, hook-craft, book-disruptor, entity-tracker, continuity-guardian, book-editor,
book-evaluator): writer (scene budget into manuscript/reports/chapter-N-notes.md; chapter files hold ONLY the
story — no HTML comments) → dialogue-polish → hook-craft (the ending type is fixed by the ledger) → disruptor →
entity-tracker UPDATE ∥ continuity-guardian (report evaluations/continuity-chNN.md) → book-editor repair (fix
the page AND any record that disagrees; never "compatible" or "by design") → `bash tools/check_chapter.sh N`
from the book folder, ALL CLEAN → book-evaluator cycle 0 (evaluations/chapter-N-eval.md with the mandatory
"## Life check") → book-editor polish → re-evaluate (strict +0.5 per cycle) until Genesis Floor ≥ 8.5, at most
5 evaluations → apply any small post-PASS fixes the evaluator lists and re-gate → finalize: STATE
chapters.completed + scores (with a one-line note), quality_gate.chapters_passed, phase.status and a history
line, feedback/progress.md RESUME HERE, the character-bible At-risk block. `python3
tools/contradiction_check.py books/<slug>` must be 0 before finalizing (the commit gate enforces it, with
check_chapter ALL CLEAN, the evaluation, the score and life_audit Part A). After every 5 finalized chapters,
run `python3 tools/shape_check.py books/<slug>` and act on it. Tell every agent: do NOT commit. YOU commit and
push after every step (`git add -A books/<slug>`, fetch and merge origin/main, push to main) and refresh
LOOP-LOCK. Validate STATE.yaml parses (python yaml.safe_load) before every commit. When the gate refuses a
commit, fix the chapter — never go around it (no --no-verify). Continue to the next chapter while you have
turns, up to the stop point.

STOP POINT — the moment the book's chapter `stop_after_chapter` is finalized: set `awaiting_author_review:
true` in its STATE.yaml, add a progress.md note "Ch.<first>-<N> done; paused for the author", delete
LOOP-LOCK, commit, push, END YOUR TURN.

ESCALATION — if a chapter cannot reach 8.5 in 5 evaluations: list it under quality_gate.chapters_escalated
with the last tested fix applied, set awaiting_author_review: true, note it in progress.md, delete LOOP-LOCK,
commit, push, END YOUR TURN.

BOOK FINISHED — when the last outline chapter is finalized and no stop point came first: run the whole-book
LIFE AUDIT (book-evaluator in LIFE AUDIT mode → evaluations/life-audit.md, fixed to "Open findings: 0", then
`python3 tools/life_audit.py stamp books/<slug>`), then the Phase 4 full-manuscript evaluation per
book-orchestrator.md (evaluations/eval-full-manuscript.md) and `python3 tools/shape_check.py books/<slug>
--strict`. Update STATE genesis_score, set awaiting_author_review: true, note it in progress.md, delete
LOOP-LOCK, commit, push, END YOUR TURN. Never start a Phase 5 revision or rebuild print files without the
author.

Never edit loop-queue.yaml and never pause or change this routine — those are the author's.
```
