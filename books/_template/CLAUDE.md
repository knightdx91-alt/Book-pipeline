# CLAUDE.md — <BOOK TITLE>

Per-book playbook. A fresh Claude Code session should read this first, then continue.
(This is a copy of the template — fill in the `<…>` placeholders for this book, and delete
whatever does not apply.)

## What this is
A book project in this monorepo, built with the shared book pipeline. Pick the run mode
and delete the other line:

- **Genesis from idea** — no existing draft; the architect builds foundation + outline +
  voice-dna + character-bible from the premise/source notes, then the chapter loop writes.
- **Revise / expand an existing draft** — source prose is staged in `research/`; the chapter
  loop REVISES it to the roadmap beats instead of inventing from scratch.

Repo workflow: see the root `CLAUDE.md`. By default this repo works only on `main` and
commits straight to it — a fork can change that (`docs/WORKFLOW-AND-HOOKS.md`).

Git identity (so commits are attributed consistently):
```
git config user.email noreply@anthropic.com
git config user.name Claude
```

## The pipeline (shared — nothing to install)
The 12 `book-*` agents, `/gemini-second-opinion` + `/grok-second-opinion`, and APODICTIC live
in the **repo root** `.claude/` + `tools/` and load automatically each session. This book uses
them directly — nothing to clone or copy in. Improvements go to the **root**, per the repo
UPDATE RULE; the only per-book pipeline file is this book's `tools/gate_config.py` (motif
ALLOWLIST, world terms, narrator). Never edit the gate scripts in `tools/` — they are identical in
every book and kept current by `python3 tools/sync_gates.py`.

Full reference: `docs/PIPELINE.md`. Character bible: `docs/CHARACTER-BIBLE.md`.

## Project layout (`books/<slug>/`)
```
books/<slug>/
├── STATE.yaml                 # READ FIRST — state, word/style gates, canon, open decisions
├── premise.md                 # forged premise (genesis runs)
├── foundation.md              # characters, theme-as-question, anchors, opening strategy
├── outline.md                 # macro-structure + per-chapter plan
├── voice-dna.md               # global voice, differentiation matrix, anti-pattern budget
├── character-bible.md         # cast VOICE/distinctness — ADD every new named character (no tics, ever)
├── ENTITY_STATE.yaml          # entity-tracker's structured canon (facts, timeline, who-knows-what)
├── research/                  # staged source: original draft, story/series bible, roadmap
├── manuscript/chapters/       # chapter-1.md ... chapter-N.md (the book)
├── evaluations/               # per-chapter eval reports + continuity/ audits
├── feedback/progress.md       # exact resume point
├── delivery/                  # editorial package + production files
└── tools/                     # the gate kit: check_chapter.sh runs them all. Edit ONLY gate_config.py
                               # (ALLOWLIST, WORLD_TERMS, DEFAULT_POV…); the scripts are shared
```
If this book is part of a series, it sits under `books/<series-slug>/<book-slug>/` and also
answers to the series bible — see `docs/SERIES.md`.

## How to continue
1. `cd books/<slug>` and read `STATE.yaml` and `feedback/progress.md`. If there is no
   `character-bible.md`, create and populate it first (from the repo root:
   `bash tools/ensure-character-bible.sh books/<slug>`) — chapter writes are blocked until it exists.
2. `ls manuscript/chapters/` and `git log --oneline` to find the last finalized chapter.
3. Produce the next chapter IN ORDER. On a revise run, locate its material in `research/`
   and REVISE/EXPAND to the roadmap beats — do not invent from scratch. Match the locked
   Ch.1 voice if one exists. Run each chapter through: write → dialogue-polish → hook-craft
   → disruptor → entity-tracker UPDATE + continuity-guardian audit (EVERY chapter, against all
   prior chapters) → editor repair → `tools/check_chapter.sh N` → evaluate → quality gate →
   sync the character bible's SPENT / CLOSED lists to the final page.
4. Commit per chapter: `git add -A && git commit -m "genesis: finalize chapter N"`. The commit
   gate re-runs every check on the staged text: a chapter listed in STATE.yaml
   `chapters.completed` must be clean and, when newly finalized, have its eval file and a score
   ≥ 8.5. Drafts are never blocked, so checkpoint freely. If it refuses, fix the chapter.

## Quality gates (all must pass before a chapter is "done")
- **Genesis Floor ≥ 8.5** (book-evaluator); below → book-editor polish loop (max 5).
- **Every mechanical gate in one command** — `bash tools/check_chapter.sh N` must print
  `ALL MECHANICAL GATES CLEAN` (it exits non-zero otherwise).
- **Style check** — `python3 tools/style_check.py` clean: simile ≤4/1k, em-dash ≤4 per chapter
  (absolute), **foreshadowing 0** (pipeline default), no NEW cross-chapter repeated phrase (add
  deliberate motifs to ALLOWLIST in `tools/gate_config.py`), tics under ceiling.
- **Figurative restraint (pipeline standard)** — characterizing comparisons only, never analytical;
  ≤1 "as if/as though" per chapter; no comparison used twice in the book; no metaphor-stacking or
  closing aphorism; `python3 tools/metaphor_check.py N` under its ceilings. Full list:
  `docs/QUALITY-GATES.md` → "The figurative-restraint standard".
- **Grammar check** — `python3 tools/grammar_check.py` clean (tier 1 gates: doubled words,
  space-before-punctuation, a/an mismatch).
- **Motif cap (author standing rule)** — no signature narrative tic-phrase may recur more than
  **3 times across the whole book**. ALLOWLIST is a *capped* registry, not an exemption:
  declaring a motif does NOT license unlimited use. Entries are `"phrase"` (cap 3) or
  `("phrase", N)` to raise the cap for a genuinely load-bearing image (keep overrides rare/small).
  The gate FAILS if any motif exceeds its cap.
- **NO TICS (author's standing law)** — `character-bible.md` records `Tic-bearer roster: NONE`:
  no character, narrator included, carries a verbal tic, catchphrase, refrain or device.
  `python3 tools/voice_wear_check.py` (self-repetition FAILS) and `python3 tools/tic_report.py
  --gate` (any non-allowlisted phrase 3+ times book-wide FAILS) run every chapter.
- **Voices from lives, not rules** — each character's voice is derived from their history (what
  they notice and refuse because of what they have lived), never assigned as a habit. Nameable-rule
  test at every evaluation; a `Verbal tic:` line other than `none` in voice-dna.md, foundation.md or
  character-bible.md makes the commit gate refuse this book's chapter commits.

## Word floor
Finished book ≥ `manuscript_min_words` (see STATE.yaml). Verify:
`wc -w manuscript/chapters/chapter-*.md`. If short, expand the thinnest chapters.
There is deliberately NO per-chapter floor — chapter lengths vary widely by design.

## Canon guardrails (settled author decisions — never violate)
- <fill in this book's settled spellings, names, world rules, locked chapters, etc.>

## Open author decisions (ask, don't invent)
- <fill in>

## Status (update as you go)
- ⚠️ TEMPLATE DEFAULT — freshly scaffolded, no source staged yet. **Update this AND
  `STATE.yaml`'s `phase.status` the moment source lands or the architect runs.** A status
  line that still says "TEMPLATE DEFAULT" is stale by definition — verify against the actual
  files (`research/`, `foundation.md`/`outline.md`, `feedback/progress.md`) rather than
  trusting it.
