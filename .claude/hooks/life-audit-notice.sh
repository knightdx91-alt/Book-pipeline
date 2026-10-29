#!/bin/bash
# ============================================================================
# PostToolUse notice: a book is being worked on that has not had its life audit done.
#
# Fires after Write / Edit / MultiEdit. If the target is a chapter file and the book's
# characters are not yet shown to come from their lives (tools/life_audit.py: Part A, the
# character bible; Part B, the whole-book life audit), it tells the session so, once per
# book per session. It never blocks: the commit gate refuses to FINALIZE a chapter without
# Part A and an evaluation "Life check"; this hook only makes sure nobody works unaware.
#
# Switch: LIFE_AUDIT_NOTICE in .claude/pipeline.conf (default: on).
# ============================================================================
set -uo pipefail
INPUT="$(cat)"

LIFE_AUDIT_NOTICE="on"
CONF="${CLAUDE_PROJECT_DIR:-$PWD}/.claude/pipeline.conf"
# shellcheck disable=SC1090
[ -f "$CONF" ] && source "$CONF"
[ "$LIFE_AUDIT_NOTICE" = "on" ] || exit 0

read -r FILE SESSION < <(printf '%s' "$INPUT" | python3 -c '
import sys, json
d = json.load(sys.stdin)
print(d.get("tool_input", {}).get("file_path", "") or "-", d.get("session_id", "") or "nosession")' 2>/dev/null || echo "- nosession")
case "$FILE" in
  */books/*/manuscript/chapters/chapter-*.md) ;;
  *) exit 0 ;;
esac
case "$FILE" in */books/_template/*|*/books/_series-template/*) exit 0 ;; esac

d="$(dirname "$FILE")"; BOOK=""
while [ "$d" != "/" ] && [ -n "$d" ]; do
  if [ -f "$d/STATE.yaml" ]; then BOOK="$d"; break; fi
  d="$(dirname "$d")"
done
[ -n "$BOOK" ] || exit 0

ROOT="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}"
REL="${BOOK#"$ROOT"/}"
MARK="${TMPDIR:-/tmp}/life-audit-notice-${SESSION}-$(printf '%s' "$REL" | md5sum | cut -c1-12)"
[ -f "$MARK" ] && exit 0

OUT="$(python3 "$ROOT/tools/life_audit.py" check "$REL" 2>/dev/null)" && exit 0
OUT="$(printf '%s\n' "$OUT" | awk '/^  - /{n++; if(n>10){if(n==11)print "  - … (full list: python3 tools/life_audit.py check '"$REL"')"; next}} {print}')"
touch "$MARK"
cat >&2 <<EOF
🧬 LIFE AUDIT NOT DONE for $REL — every character's voice must come from their life (author, 2026-10-29).
$OUT
What to do:
  - Part A: complete each character card in character-bible.md (Life, the four axes, "Verbal tic: none — …").
    The commit gate refuses to finalize any chapter of this book until Part A is clean.
  - Part B: run book-evaluator in LIFE AUDIT mode over every chapter (evaluations/life-audit.md, 0 open
    findings), then: python3 tools/life_audit.py stamp $REL
This notice shows once per book per session; the work above is still owed.
EOF
exit 2
