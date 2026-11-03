#!/usr/bin/env bash
# ============================================================================
# new-book.sh — scaffold a new book FOLDER inside this monorepo (books/<slug>/)
# from books/_template/. No new repo, no GitHub step — everything lives on `main`.
#
# Usage:
#   bash tools/new-book.sh <slug> "<Book Title>" [--series <series-slug> [--position N]]
#   bash tools/new-book.sh <slug> "<Book Title>" --in <folder>
#
# Examples:
#   bash tools/new-book.sh the-glass-road "The Glass Road"
#   bash tools/new-book.sh emberfall-book-2 "A Vault of Ash" --series emberfall --position 2
#   bash tools/new-book.sh the-glass-road "The Glass Road" --in gifts
#
# With --series the book is created at books/<series-slug>/<slug>/ instead, and its
# STATE.yaml gets a filled-in `series:` block (bible + previous book) so the pipeline
# carries canon forward. See docs/SERIES.md.
#
# With --in the book is created at books/<folder>/<slug>/ as a STANDALONE book — no
# series block, no shared bible. Use it to group books that belong together for a reason
# other than shared canon (e.g. books written for one person). The folder is created with
# a README.md if it does not exist yet; add the book to that README's table.
#
# Run from the repo root.
# ============================================================================
set -euo pipefail

SLUG=""; TITLE=""; SERIES=""; POSITION=""; GROUP=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --series)   SERIES="${2:-}"; shift 2 ;;
    --position) POSITION="${2:-}"; shift 2 ;;
    --in)       GROUP="${2:-}"; shift 2 ;;
    -h|--help)  sed -n '2,26p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *)
      if [[ -z "$SLUG" ]]; then SLUG="$1"
      elif [[ -z "$TITLE" ]]; then TITLE="$1"
      else echo "error: unexpected argument '$1'" >&2; exit 1; fi
      shift ;;
  esac
done

if [[ -z "$SLUG" || -z "$TITLE" ]]; then
  echo 'usage: bash tools/new-book.sh <slug> "<Book Title>" [--series <series-slug> [--position N] | --in <folder>]' >&2
  exit 1
fi
if [[ -n "$SERIES" && -n "$GROUP" ]]; then
  echo "error: use --series OR --in, not both (a series folder already groups its books)." >&2
  exit 1
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TPL="$ROOT/books/_template"
TODAY="$(date +%Y-%m-%d)"

if [[ -n "$SERIES" ]]; then
  SERIES_DIR="$ROOT/books/$SERIES"
  [[ -d "$SERIES_DIR" ]] || {
    echo "error: series folder books/$SERIES does not exist." >&2
    echo "       create it first: bash tools/new-series.sh $SERIES \"<Series Name>\"" >&2
    exit 1; }
  DEST="$SERIES_DIR/$SLUG"
  REL="books/$SERIES/$SLUG"
elif [[ -n "$GROUP" ]]; then
  case "$GROUP" in _template|_series-template|_assets|*/*|.*)
    echo "error: --in takes a single folder name under books/ (got '$GROUP')." >&2; exit 1 ;; esac
  GROUP_DIR="$ROOT/books/$GROUP"
  if [[ -f "$GROUP_DIR/STATE.yaml" ]]; then
    echo "error: books/$GROUP is itself a book, not a folder of books." >&2; exit 1
  fi
  DEST="$GROUP_DIR/$SLUG"
  REL="books/$GROUP/$SLUG"
else
  DEST="$ROOT/books/$SLUG"
  REL="books/$SLUG"
fi

[[ -d "$TPL" ]] || { echo "error: template not found at $TPL" >&2; exit 1; }
[[ -e "$DEST" ]] && { echo "error: $DEST already exists" >&2; exit 1; }

# A new --in folder gets a README so the grouping explains itself.
if [[ -n "$GROUP" && ! -f "$GROUP_DIR/README.md" ]]; then
  mkdir -p "$GROUP_DIR"
  cat > "$GROUP_DIR/README.md" <<EOF
# books/$GROUP/

A folder of standalone books kept together. Each book inside is a full book project using
the shared root pipeline; none shares canon with another (that would make it a series —
see docs/SERIES.md).

| Folder | Title | Status |
|---|---|---|
EOF
fi

# Full working structure for a book project.
mkdir -p "$DEST"/{research,manuscript/chapters,evaluations/continuity,feedback,delivery/editorial,delivery/production,voice-bank/samples,tools}

# Seed from the template.
[[ -f "$TPL/STATE.yaml" ]]            && cp "$TPL/STATE.yaml" "$DEST/STATE.yaml"
[[ -f "$TPL/CLAUDE.md" ]]             && cp "$TPL/CLAUDE.md"  "$DEST/CLAUDE.md"
[[ -f "$TPL/character-bible.md" ]]    && cp "$TPL/character-bible.md" "$DEST/character-bible.md"
[[ -f "$TPL/tools/style_check.py" ]]  && cp "$TPL/tools/style_check.py"  "$DEST/tools/style_check.py"
[[ -f "$TPL/tools/grammar_check.py" ]]&& cp "$TPL/tools/grammar_check.py" "$DEST/tools/grammar_check.py"
[[ -f "$TPL/tools/voice_wear_check.py" ]]&& cp "$TPL/tools/voice_wear_check.py" "$DEST/tools/voice_wear_check.py"
[[ -f "$TPL/tools/tic_report.py" ]]      && cp "$TPL/tools/tic_report.py"      "$DEST/tools/tic_report.py"
# The rest of the per-chapter gate kit (proven on The Hour of Ash): figurative load + sentence shape,
# rhythm, show/tell, the one-command gate runner, the reading-copy PDF builder, and gate_config.py —
# the ONLY gate file a book edits (the scripts stay identical to the template; tools/sync_gates.py).
for t in metaphor_check.py rhythm_check.py show_tell_check.py closed_check.py closed_ledger.tsv check_chapter.sh build_pdf.py \
         gate_config.py; do
  [[ -f "$TPL/tools/$t" ]] && cp "$TPL/tools/$t" "$DEST/tools/$t"
done
chmod +x "$DEST/tools/check_chapter.sh" 2>/dev/null || true
[[ -f "$TPL/delivery/ebook.yaml" ]]     && cp "$TPL/delivery/ebook.yaml" "$DEST/delivery/ebook.yaml"
[[ -f "$TPL/delivery/cover.yaml" ]]     && cp "$TPL/delivery/cover.yaml" "$DEST/delivery/cover.yaml"
[[ -f "$TPL/delivery/acx.yaml" ]]       && cp "$TPL/delivery/acx.yaml" "$DEST/delivery/acx.yaml"

# Fill placeholders.
sed -i "s|<BOOK TITLE>|$TITLE|g; s|<YYYY-MM-DD>|$TODAY|g; s|books/<slug>|$REL|g" \
  "$DEST/STATE.yaml" "$DEST/CLAUDE.md" "$DEST/character-bible.md" 2>/dev/null || true

# Series wiring: uncomment and fill the series: block in STATE.yaml.
if [[ -n "$SERIES" ]]; then
  SERIES_NAME="$(sed -n 's|^# ||p' "$ROOT/books/$SERIES/README.md" 2>/dev/null | head -1)"
  SERIES_NAME="${SERIES_NAME:-$SERIES}"
  POSITION="${POSITION:-0}"

  # The previous book is the sibling folder at position N-1, if we can find one.
  PREV=""
  if [[ "$POSITION" =~ ^[0-9]+$ ]] && [[ "$POSITION" -gt 1 ]]; then
    while IFS= read -r cand; do
      [[ -f "$cand/STATE.yaml" ]] || continue
      p="$(grep -E '^\s+position:' "$cand/STATE.yaml" 2>/dev/null | head -1 | grep -oE '[0-9]+' || true)"
      [[ "$p" == "$((POSITION - 1))" ]] && PREV="../$(basename "$cand")"
    done < <(find "$ROOT/books/$SERIES" -mindepth 1 -maxdepth 1 -type d)
  fi

  python3 - "$DEST/STATE.yaml" "$SERIES_NAME" "$POSITION" "$PREV" <<'PY'
import sys
path, name, position, prev = sys.argv[1:5]
s = open(path).read()
block = f'''series:
  name: "{name}"
  position: {position}
  bible: "../SERIES-BIBLE.md"        # canon shared by every book in the series
  previous_book: "{prev}"{"" if prev else "    # set once an earlier book exists"}
  carry_forward: [character-bible.md, ENTITY_STATE.yaml, voice-dna.md]
'''
marker = '# SERIES — delete this block for a standalone book. See docs/SERIES.md.\n'
start = s.find(marker)
if start != -1:
    end = s.find('\ndecisions:', start)
    s = s[:start] + '# SERIES — this book is part of a series. See docs/SERIES.md.\n' + block + '\n' + s[end + 1:]
else:
    s = s.rstrip() + '\n\n' + block
open(path, 'w').write(s)
PY
fi

cat > "$DEST/feedback/progress.md" <<EOF
# Progress — $TITLE

Scaffolded $TODAY by tools/new-book.sh into $REL/.

## Next steps
1. Stage source material into research/ (draft + any roadmap/bible).
2. Fill STATE.yaml (premise, genre, comps, canon, guardrails, open decisions).
3. Edit tools/style_check.py ALLOWLIST with this book's deliberate motifs.
4. Architect pass — foundation.md + outline.md + voice-dna.md + character-bible.md.
   The architect SELECTS a macro-structure per book (Section 0.5); it will NOT
   default to 3-act/20-chapters.
5. Run the chapter loop in order; commit per chapter.

## Resume point
Nothing drafted yet.
EOF

if [[ -n "$SERIES" ]]; then
  cat >> "$DEST/feedback/progress.md" <<EOF

## Series
Part of "$SERIES_NAME" (position ${POSITION}). Read \`books/$SERIES/SERIES-BIBLE.md\` before
the architect runs, and run the carry-over checklist at the bottom of it (character bible,
ENTITY_STATE, naming registry). Add this book to the series README table.
EOF
fi

if [[ -n "$GROUP" ]] && ! grep -q "\`$SLUG/\`" "$GROUP_DIR/README.md"; then
  printf '| `%s/` | %s | Scaffolded %s |\n' "$SLUG" "$TITLE" "$TODAY" >> "$GROUP_DIR/README.md"
fi

echo "Created $REL/ (\"$TITLE\"). Next: stage source material, fill STATE.yaml, run the architect."
[[ -n "$SERIES" ]] && echo "Series wiring written to $REL/STATE.yaml — now do the carry-over checklist in books/$SERIES/SERIES-BIBLE.md."
echo "Then commit:  git add $REL && git commit -m \"Scaffold $TITLE\""
