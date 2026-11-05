# Quality gates

Everything a chapter has to clear, and why each gate exists. Two independent layers: the
**judgement layer** (the evaluator's scores) and the **mechanical layer** (Python scripts
that count things). Neither can substitute for the other — a model can talk itself into
thinking a chapter is clean; `grep` can't.

## The Genesis Score — 7 dimensions

1. **Originality** (genre-adjusted)
2. **Theme** (as a question, never an answer)
3. **Characters** — including the cover-the-name test and the tic-proliferation scan
4. **Prose & voice**
5. **Pacing & coherence** — the #2 predictor of commercial success in the benchmark
6. **Emotion** — assessed against the book's engagement type, not a single empathy standard
7. **Configurable** — set per book in `STATE.yaml` (structure, world-building,
   intellectual engagement, momentum, or identity effect)

**The floor is the score.** A chapter is as strong as its weakest dimension. Both floor and
average get recorded, but gates are on the floor — that is what stops a chapter with
brilliant prose and no characters from passing on its average.

### The gate

- **Hard floor** (genre-adjusted): literary 7.5, commercial 7.0, thriller 7.0, memoir 7.5,
  prescriptive NF 7.0. Below this a chapter is *broken* and never ships.
- **Pass** = **Floor ≥ 8.5 AND Casual Reader ≥ 8.5.** Nothing else is a pass. "Good enough"
  is not a state this pipeline has.
- In between: the polish loop. `book-editor` fixes only the 1–2 dimensions holding the
  floor down, quoting the evaluator's "PATH TO 8.5" and the "Strengths to PRESERVE" list —
  the second half matters, since the classic revision failure is fixing a weakness by
  flattening a strength. Max 5 cycles, then escalate.

### Anti-inflation

A model scoring prose produced by the same model is at maximum bias, so the protocol
assumes 0.5–1.0 of inflation by default:

- No score may jump more than **+0.5 per revision cycle**. So 7.5 → 8.5 takes at least two
  cycles. That is expected — budget for it rather than abandoning the loop early.
- Every score needs **textual evidence**: a cited passage.
- A floor above 8.0 without extraordinary evidence should be **challenged**.
- The evaluator scores chapters it did **not** write.

## CVI — the Commercial Viability Index

Co-equal with the Genesis Score, because the benchmark showed the two measure different
things: floor-7.0 books in the sample sold 62M copies between them; floor-8.5 books sold
6M. Craft quality does not predict sales.

- **Genesis Score** governs *revision priority* — what to fix, in what order.
- **CVI-Launch** governs *submission readiness* — commercial pacing, the Tomorrow Test,
  the casual reader's verdict, shareability, concept pitch, human closeness.
- **CVI-Legacy** governs *long-term potential* — originality, theme depth, cultural
  vocabulary, re-readability.

**When Genesis and CVI diverge by 2.0+, the divergence is itself the finding**: well-crafted
but commercially fragile, or commercially potent but critically limited. Both are useful to
know before you publish; neither is automatically a problem to fix.

## The reader simulation

Five readers, run against every chapter. They exist because "is this good?" is the wrong
question — different readers fail a book for different reasons.

| Reader | Fails on |
|---|---|
| **The Devourer** | Boredom. Would they keep turning pages? |
| **The Critic** | Craft. Cliché, unearned emotion, sloppy structure. |
| **The Hostile** | Everything. Fed by the hostile persona from `reader-personas.md`. |
| **The Casual Reader** | Effort. The gate reader — must score ≥ 8.5 to pass. |
| **The Devoted Reader** | Genre expectations, when the genre has them. |

Plus the **Tomorrow Test** (what concrete anchors does the reader still remember tomorrow?),
the **Discovery Test** on chapter 1 (BUY / MAYBE / PUT BACK from three pages) and the
**Residue Test** on the final chapter (emotional residue, not a cliffhanger).

## The 23-pattern anti-AI scan

Ten surface patterns (forced symmetry, empty poetic vocabulary, rule of three, excessive
em-dashes, empty metaphors, "And" openings, pseudo-philosophical closings, excessive
parallelism, over-smooth transitions, described emotions) and ten deep ones. The deep ones
are the ones that matter, because they survive editing (#21–#23 were added in 2026-11):

**#11 Explanatory Extension** — observations that explain themselves; similes with an
extension that unpacks the comparison. The single most reliable AI fingerprint, and the
disruptor's priority-one target. Write similes **raw**; do not extend them.

Then: #12 binary negation openers ("Not X. Not Y. It was Z."), #13 precision flex
(unnecessarily exact numbers), #14 emotional control demonstration (notice → manage →
continue, always successfully), #15 authoritative description (settings with no gaps or
wrong impressions), #16 philosophical asides (thoughts that work on coffee mugs), #17 clean
dialogue (orderly turn-taking, no interruptions or cross-talk), #18 thematic echo chamber
(every detail resonates; zero texture, zero noise), #19 graduated reveal (the same
establish → anomaly → escalate → close shape every chapter), #20 emotional temperature
reports at even intervals, #21 **the sitcom quip** — a character commenting on their own
feelings with a polished comic tag, often announcing how they will react ("I'll be upset
about it loudly, for hours"), usually on an emotional peak, where it undercuts the feeling.
Test: would this person, now, say it, or is the author being clever? A quip that returns as
a callback is a catchphrase, so it also breaks the no-tics law. #22 **over-specified
ordinary** — an everyday object or place given more attributes than the moment needs, incl.
the arrival "survey" of everyone in view. A reader's example: "this see-through glass that has
a white straw with foam coating the bottom" for *her drink*. Name ordinary things plainly; one
telling detail beats three accurate ones. #23 **expertise on display** — a character's trade
knowledge explained to the reader beyond what the scene needs ("too technical"). Show it in
one act or judgment when the scene turns on it; otherwise cut it.

The bands below were benchmarked on patterns 1–20 and stay the same with #21–#23.

Scoring is by **density per 1,000 words**, not raw count, and thresholds are
**genre-adjusted** — human bestsellers score 0–13/20 on this scan, and commercial fiction
is *supposed* to hit more of these than literary fiction. Clean bands: literary 0–3,
memoir 0–4, commercial 0–8, prescriptive NF 0–12.

**Prevention beats detection.** The whole anti-AI apparatus is aimed at not writing these
in the first place — the writer works under the anti-pattern budget, the architect varies
structure, the bible caps tics. The scan is the backstop.

## The mechanical gates

Scripts in `books/<slug>/tools/`. They are deterministic, they gate by exit code, and they
catch what judgement misses across a whole manuscript. Every book carries a **byte-identical
copy** of the same kit (see "One kit, every book" below); a book's own choices live in its
`tools/gate_config.py`, never in the scripts.

### `style_check.py`

```bash
python3 books/<slug>/tools/style_check.py
python3 books/<slug>/tools/style_check.py --max-simile 4
```

- **Verbal tics** — crutch words (just, suddenly, seemed, somehow, for a moment…) over a
  ceiling.
- **Repeated phrases** — distinctive 4–6 word n-grams reused within or across chapters.
- **Simile/metaphor load** — markers per 1,000 words against a ceiling.
- Reports adverb (-ly) and em-dash density per chapter.

**The ALLOWLIST is per-book** and lives in the book's `tools/gate_config.py` (below) — your
deliberate motifs are yours. It is also **a capped registry, not an exemption**:

> **The motif cap.** No signature narrative phrase may recur more than **3 times across a
> whole book**. Declaring a motif in the ALLOWLIST does *not* license unlimited use — it
> exempts the phrase from the generic repeat check while still holding it to the cap.
> Entries are `"phrase"` (cap 3) or `("phrase", N)` to raise the cap for a genuinely
> load-bearing image. Keep overrides rare and small. The gate fails if a motif exceeds its
> cap.

That rule exists because a motif is only a motif at low frequency. At the seventh use it
is a tic, and readers notice the shape of it before they notice the meaning.

### `grammar_check.py`

```bash
python3 books/<slug>/tools/grammar_check.py
python3 books/<slug>/tools/grammar_check.py --languagetool     # optional tier 2
```

**Tier 1 gates** (deterministic, near-zero false positives): doubled consecutive words
("the the", "Bella Bella"), space before punctuation, a/an mismatch. **Tier 1 reports**
(non-gating, needs judgement): the longest sentences per chapter, double spaces. **Tier 2**
(optional, never gates): tense/agreement/dangling-modifier scan via LanguageTool — an
assist, not an authority, because it is false-positive-prone on fiction dialogue.

### `voice_wear_check.py`

```bash
python3 books/<slug>/tools/voice_wear_check.py
```

Shipped with every new book. The Amelia Lesson made mechanical: three layers —
book-wide **retired phrases** (a hard gate; seeded with "never once"), **auto-detected
self-repetition per POV** (no configuration; it finds phrases a POV repeats across its own
chapters), and optional **named-device caps** per character. Multi-POV books get a
`feedback/pov-map.txt` (`chapter-N: Name` per line); single-POV books can skip it.

### `tic_report.py --gate` — the no-tics gate (shipped with every book)

```bash
python3 books/<slug>/tools/tic_report.py --gate      # every chapter
```

The author's standing law is that **no character, narrator included, carries a verbal tic,
catchphrase, refrain or device — in any book, ever.** `voice_wear_check.py` catches a POV
repeating itself across chapters (its self-repetition findings FAIL, not warn). This gate
closes the other door: any content-rich phrase of 3–6 words recurring **3+ times across the
whole book**, and any spoken phrase of 3+ words recurring in dialogue (a catchphrase
forming), fails the chapter. The only exemptions are the few allowlisted object-motif
phrases (≤5, each capped at 3 uses) and a short list of unavoidable world terms (place
names, titles). On a finished unguided draft it typically finds a dozen lines the writer
never noticed — "for the first time" fourteen times, a character's favourite saying six
times — which is exactly the creep it exists to stop.

It also carries a **gesture layer**, because a tic does not need repeated words: a cast
that keeps picking things up and setting them down, nodding, swallowing, looking away or
pausing "for a long moment" is repeating stage business with the wording varied. The
script counts gesture *classes* by meaning (object handling, nods, shrugs, sighs,
swallows, breath beats, jaws, looking/turning away, "a long moment", hair, grips, eyes,
lips, head shakes, bending over the work) book-wide and per chapter, and fails three shapes of cluster: **a scene
running on one gesture** (3+ of a class within 500 words — the reader-visible tic: a
headmistress who sets down the paper, takes off her spectacles, picks them up, turns them
over, puts them back on, all between lines of one conversation); a chapter over its cap
(4, or one per 1,000 words for a long chapter; reaching the cap fails); and, once the manuscript has 20,000 words,
more than 0.3 per 1,000 words across the book. Measured on an earlier finished book it
found "a long moment" 65 times and object handling 49 times with eight scene clusters —
the exact reflex a reader had noticed. The handling class is deliberately narrow
(set/put down, pick up, take out of, put back, hold out, turn over) so that functional
actions and idioms ("put money on it", unpacking a bag) do not fire it; the evaluator
judges the business the regex cannot classify. Extend `GESTURE_CLASSES` in the book's
copy when a new piece of business starts to recur.

A third layer, **RHYTHM & VOICE REFLEXES**, counts narration only (speech and italic documents
excluded): **AND-CHAINS**, sentences with four or more "and"s, capped at max(9, words ÷ 900) per chapter
(one designed held sentence is a device; a dozen is the narrator's default rhythm — one earlier book ran 2–8
early and drifted to 20–26 late), and **CREDENTIAL ASIDES**, the book-specific phrases by which a narrator
files the world under her own expertise (`CREDENTIAL_PATTERNS` in the book's copy; capped at 4 per chapter).
The echo scan also catches **PRONOUN-SWAPPED** echoes: 5–6-word phrases compared with I/she/he/we/they
(and the object and possessive forms) folded together, so "She stayed where she was" in one chapter and "I
stayed where I was" in a later one count as the same move. A match must carry a content word of 5+ letters
that is not a speech verb or a spatial idiom ("at the bottom of" stays out).

The echo scan also lists **COMMAND ECHO candidates**: a short quoted order whose verb returns at the head of
the next narration paragraph ("Hold that corner." / "I held it…"), the narrator answering an order by repeating
it as compliance. Defiance and plain narrative match too, so the list is judged by hand and never fails; a
book allows about three real ones. It exists because the move slipped past the writer, the disruptor and the
bible in Hour of Ash Ch.9.

The **ECHO SCAN** (`--echoes N`) also reads the book's `voice-bank/samples/` when there is one: a 5+-word phrase
shared with a benchmark sample is listed as an echo from "voice-bank", because the samples are register targets,
never text to reuse (shorter matches are left out; the samples share the book's own nouns).

It also counts **NEGATION PIVOTS**: a short negated clause hinged on a semicolon to a pronoun that says
what happened instead ("the mule did not pull; she sat back"). That is define-by-negation in miniature,
and it reads as a device quickly. The cap is 1 per chapter, and the gate fails at 3 book-wide. The pattern
is deliberately narrow, so an ordinary negative sentence followed by a new one does not fire.
Two **NARRATOR MOVES** are capped at 1 per chapter: a paragraph opening "So I…" (the narrator's consequence
hinge) and "before I had decided/thought…" (the body outrunning the mind). A "So" opener in 4+ consecutive
chapters prints a WATCH without failing, so the streak shows before it hardens.
A **SHORT REPLY** refrain fails too: the same one- or two-word spoken line ("No.", "Yes.", "Go on.") more than
4 times in a chapter, names called out excepted. The phrase layers start at three words, so a one-word reply
could repeat unseen (Hour of Ash Ch.11 had "No." eleven times).

Because a capped habit moves rather than dies, the whole **HINGE FAMILY** of paragraph openers (So / Then /
After that / Afterward / Later / Next) is also capped, at max(3, words ÷ 2,500) per chapter.

A second layer, **PROP FIDGET**, follows a single object through a scene — including "it" and "them"
back to the prop named last — and fails when it is fidgeted with (turned, set down, picked up, taken
off, put back, held in the fingers or the mouth) 3+ times within 400 words. That is the exact shape of
an earlier book's spectacles scene, where the prop does the acting between lines of dialogue. Real
action (fighting for a bag, packing a parcel) uses other verbs and does not fire.

### `shape_check.py` — the predictability audit (shared, book-agnostic)

```bash
python3 tools/shape_check.py books/<slug>            # every ~5 chapters, from the repo root
python3 tools/shape_check.py books/<slug> --strict   # Phase 4: exit 1 on any flag
```

No per-chapter gate can see the loudest machine tell, which lives *between* chapters: every
chapter the same length, opening the same way, closing on a punch-line, with the same number
of scene breaks and the same dialogue share. This script measures the shape of every chapter
and flags uniformity (`LEN-CLUSTER`, `OPEN-RUN`, `END-RUN`, `PUNCH-REFLEX`, `DIALOGUE-FLAT`,
`BREAKS-SAME`, `RHYTHM-FLAT`, …). It is the mechanical counterpart of the architect's
Anti-Predictability Ledger (book-architect §0.5 Step 5): the ledger plans the variety, the
Writer is prompted from it, and this script proves the manuscript actually kept it. A flag
on finalized chapters means revising the most recent offender's opening or closing — a
signature change, not a rewrite.

### The rest of the kit — shipped with every new book

Proven on *The Hour of Ash* and seeded into every book by `new-book.sh`:

- **`metaphor_check.py`** — figurative load and sentence shape. `style_check` counts only simile
  markers; this finds bare metaphor ("he was a furnace", "the machine of himself"), "as ADJ as"
  similes and appositive image-nouns by construction, and the share of 40+-word sentences.
  Ceilings: ≤6 figurative markers per 1,000 words, ≤18% long sentences (calibrate per register).
- **`rhythm_check.py`** — the observation / reflection / expanded-reflection paragraph template.
- **`show_tell_check.py`** — dialogue share, filter verbs and abstraction; flags the heaviest
  telling paragraphs so they become scene before the evaluator sees them.
- **`closed_check.py N`** + **`closed_ledger.tsv`** — the machine-readable half of the character
  bible's SPENT / CLOSED ledger. Each line is `<regex> TAB <closed after chapter N> TAB <label>`;
  a chapter after N that reuses the construction FAILS. The bible sync adds a line whenever it marks
  something SPENT/CLOSED/CUT that can be written as a regex (on *The Hour of Ash* an evaluator spent
  a whole cycle finding ten closed devices by hand that had been on the page since the draft).
- **`check_chapter.sh N`** — runs every gate for chapter N in one go (style, grammar, rhythm,
  show/tell, voice-wear, the tic gate, the echo scan, the closed ledger, metaphor, word count, shape audit) and
  **exits non-zero if any line says FAIL**. A chapter is mechanically clean only when it prints
  `ALL MECHANICAL GATES CLEAN`.
- **`build_pdf.py`** — a 6×9 reading-copy PDF of the chapters so far (`--upto N`); title from STATE.yaml.

### One kit, every book — `gate_config.py` and `sync_gates.py`

The gate scripts are the pipeline's, so every book runs the same standard — the one proven
on *The Hour of Ash*. A book never edits its copy of a script. Everything book-specific goes
in **`books/<slug>/tools/gate_config.py`**: the motif `ALLOWLIST` (≤5, cap 3 each) and its
`MOTIFS` / `SELF_REPEAT_ALLOW` mirrors, `WORLD_TERMS` (proper nouns the story cannot avoid),
the narrator's `CREDENTIAL_PATTERNS`, `DEFAULT_POV`, `EXTRA_RETIRED` phrases, and — only on
an author ruling recorded in STATE.yaml — threshold overrides (`STYLE_DEFAULTS`,
`METAPHOR_DEFAULTS`).

```bash
python3 tools/sync_gates.py --all              # bring every book's kit to books/_template/tools
python3 tools/sync_gates.py --check --all      # report books that lag (exit 1)
python3 tools/sync_gates.py books/<slug>       # one book
```

To improve a gate, edit `books/_template/tools/<script>`, run `sync_gates.py --all`, and commit
the template and the books together — the commit gate refuses a template change that has not
reached every book. A book written before `gate_config.py` existed gets one on its first sync,
built from its old scripts. Old "deliberate motif" and per-character device lists are *not*
carried over as exemptions (under the no-tics law they are the habits the gates catch); they
are left in `gate_config.py` as migration notes for the reviser, and a book's looser old
threshold is replaced by the standard.

## The commit gate — checked on every commit, no matter who commits

The agents are told to run `check_chapter.sh`; the commit gate makes it impossible to skip.
`.githooks/pre-commit` runs **`tools/chapter_gate.py`** on every commit — a session, a
sub-agent, a scheduled loop or a person at a terminal — because git runs it, not the model.
The SessionStart hook and `tools/install.sh` point git at it (`core.hooksPath = .githooks`),
and `bash tools/doctor.sh` says if it is not wired.

For each book with staged chapter work it checks, against the **staged** text:

| What | Blocks when |
|---|---|
| The book's gate kit | it lags `books/_template/tools` (run `sync_gates.py`) |
| The motif allowlist | `tools/gate_config.py` `ALLOWLIST` holds more than 5 phrases |
| The rulebooks | `character-bible.md` is missing, or `voice-dna.md` / `foundation.md` / `character-bible.md` gives any character a `Verbal tic:` other than `none`, or hands anyone a device in any wording ("he counts things", "starts counting", "prices feelings in coppers", "rates rooms"; quoted page lines don't count) |
| A **finished** chapter (listed in STATE.yaml `chapters.completed`) that changed | `check_chapter.sh N` is not ALL CLEAN |
| A chapter **newly added** to `chapters.completed` (voices from lives) | the book's character bible fails Part A of `tools/life_audit.py` (a card without its **Life** field, an axis, or `Verbal tic: none`), or the chapter's evaluation has no `## Life check` section (author, 2026-10-29; docs/CHARACTER-BIBLE.md → "Voices from lives") |
| Any staged chapter file | it **adds** an HTML comment (hidden text). Chapter files hold only the story: heading, optional dateline, prose. Working notes (scene budgets, word counts, pass logs, the reason a chapter lands short) go to `manuscript/reports/chapter-N-notes.md` (author, 2026-10-28) |
| A chapter **newly added** to `chapters.completed` | no `evaluations/chapter-N-eval.md`, or its STATE.yaml score is under the Genesis Floor (`GENESIS_FLOOR`, 8.5), or the book's `ENTITY_STATE.yaml` holds any open contradiction (author, 2026-10-27: zero across the book; `tools/contradiction_check.py`) |
| Chapter files outside `manuscript/chapters/chapter-N.md` | always — the gates cannot read them there |

**Drafts are never blocked.** A chapter not yet in `chapters.completed` is checked and
reported on every commit, so a loop can checkpoint freely; the block lands the moment it is
finalized. A pure renumbering (same text, new number) is not re-checked.

**No exceptions (author, 2026-10-27).** There are no grandfathered chapters, no recorded
"legacy debt", and no exemption list larger than five motifs. A book written before these
gates is held to them like any other: its chapters that do not pass are moved from
`chapters.completed` to `chapters.revision_required` in STATE.yaml, and each returns to
`completed` only when it is ALL CLEAN, has a fresh evaluation, and scores at or above the
Genesis Floor. `completed` therefore always means one thing: it passes today's standard.

Going around it is blocked too: `protect-gates.sh` (PreToolUse) refuses `git commit
--no-verify` / `-n`, any change to `core.hooksPath`, removing `.githooks`, committing to this
repo through the GitHub API (those calls never run git hooks), and setting
`CHAPTER_GATES="off"` — that switch in `.claude/pipeline.conf` is the author's alone.

```bash
python3 tools/chapter_gate.py check books/<slug> [N …]   # the same verdicts on the working tree, any time
```

### The figurative-restraint standard (pipeline default)

The architect writes these into every `voice-dna.md`; the writer drafts under them; the gates and
the evaluator enforce them:

- comparisons are **characterizing** (make the reader see or smile), never **analytical** (never
  interpret a feeling) — aim ≤3/1k, gate ≤4/1k; none under real fear, grief or at a climax;
- "as if / as though" ≤1 per chapter; no comparison used twice in a book; rotate source domains;
- no metaphor-stacking, no lyrical escalation, no closing aphorism;
- ≤1 present-tense generalisation in past narration per chapter;
- em-dash ≤4 per chapter, absolute;
- **no foreshadowing** (`style_check --max-foreshadow 0` is the default; relax only by author ruling);
- **voices come from lives, not rules**: a card notes how a character compares things only where it
  follows from who they are, with the reason; an invented habit is a tic (the nameable-rule test: if a
  reader could state the rule after one chapter, loosen it);
- **narrated states count like gestures**: no character's physical state noted more than 3 times
  a chapter (the evaluator counts them by hand, exhaustively, on the first pass);
- the character bible keeps **SPENT / CLOSED lists**, and nothing on them is rebuilt in new words.

### The word floor

```bash
wc -w books/<slug>/manuscript/chapters/chapter-*.md
```

Gated on the **book total** against `manuscript_min_words`. There is deliberately **no
per-chapter floor** — a per-chapter minimum recreates the uniform 20 × 5,000-word shape
the architect works hard to avoid. `shortest_chapter_floor` is only a sanity check on the
shortest allowed chapter.

## Cross-model second opinions

The evaluator shares a model family with the writer, which makes it blind in exactly the
places the writer is.

```bash
bash tools/gemini_review.sh books/<slug>/manuscript/chapters/chapter-12.md
bash tools/grok_review.sh   books/<slug>/manuscript/chapters/chapter-12.md "focus on the middle sag"
```

Or the slash commands `/gemini-second-opinion` and `/grok-second-opinion`.

The editor persona and book briefing are **derived from the book** by
`tools/review_context.py`: it walks up to the nearest `STATE.yaml` and builds the context
from title, genre, premise, comps, series position and the settled guardrails (so the
outside model doesn't propose undoing decisions you already made). Override it per book by
writing `books/<slug>/review-context.md`, or per run with `REVIEW_CONTEXT="..."`.

Keys live **outside the repo**: `~/.gemini_env` / `~/.grok_env` (mode 600) or the
environment. Never commit them.

Treat the result as a second opinion, not an authority. Where two different models agree,
the finding is high-confidence. Where an outside model objects to something your canon
settled deliberately, note it and move on.

## APODICTIC

`tools/apodictic/` is a full developmental-editing plugin (enabled in `.claude/settings.json`)
that works at the manuscript level rather than the chapter level: structural diagnosis,
plot-architecture selection, specialized audits (scene, character architecture, emotional
craft, comedy, consent, interiority, shelf positioning), submission-readiness verdicts, and
a nonfiction argument engine. Start with `/apodictic:start`, which routes you in two or
three questions. Use it when a finished draft has a *structural* problem — the chapter loop
polishes chapters, and no amount of chapter polish fixes a spine.

## The running order

```bash
# per chapter, after the agent loop — every gate in one command (non-zero exit = not clean)
bash books/<slug>/tools/check_chapter.sh N
git add -A && git commit -m "finalize chapter N"   # the commit gate re-runs every check on the staged text

# every chapter (the drift policy proven on The Hour of Ash)
#   entity-tracker UPDATE, continuity-guardian audit of the new chapter against ALL prior chapters

# at the end
wc -w books/<slug>/manuscript/chapters/chapter-*.md    # word floor
#   full-manuscript evaluation, then Phase 5 revision to floor 8.5 everywhere
```
