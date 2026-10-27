#!/bin/bash
# ============================================================================
# PreToolUse guard: the chapter quality gate cannot be skipped.
#
# The gate itself is a git pre-commit hook (.githooks/pre-commit -> tools/chapter_gate.py), so it
# runs for every commit whoever makes it. This guard closes the ways a session could go AROUND it:
#   - git commit --no-verify / -n            (skips pre-commit)
#   - changing core.hooksPath                (unhooks .githooks)
#   - committing through the GitHub API      (push_files / create_or_update_file / delete_file never
#                                             run git hooks)
#   - setting CHAPTER_GATES="off" in pipeline.conf (only the author turns the gate off, by hand)
# Exits 2 with the reason on stderr, which Claude Code feeds back instead of running the call.
# Switch: CHAPTER_GATES in .claude/pipeline.conf (this guard stands down only when it is "off").
# ============================================================================
set -uo pipefail
INPUT="$(cat)"

CHAPTER_GATES="enforce"
CONF="${CLAUDE_PROJECT_DIR:-$PWD}/.claude/pipeline.conf"
# shellcheck disable=SC1090
[ -f "$CONF" ] && source "$CONF"
[ "$CHAPTER_GATES" = "off" ] && exit 0

block () {
  echo "🛑 CHAPTER GATE: $1 Every commit in this repo runs the book pipeline's quality gate (tools/chapter_gate.py — docs/QUALITY-GATES.md). Fix what it reports instead of going around it." >&2
  exit 2
}

field () { printf '%s' "$INPUT" | python3 -c "import sys,json; d=json.load(sys.stdin); v=d$1; print(v if isinstance(v,str) else json.dumps(v))" 2>/dev/null || true; }
TOOL="$(field '.get("tool_name","")')"

case "$TOOL" in
  *push_files*|*create_or_update_file*|*delete_file*)
    REPO="$(field '.get("tool_input",{}).get("repo","")' | tr '[:upper:]' '[:lower:]')"
    case "$REPO" in
      books) block "writing to the Books repo through the GitHub API ($TOOL) skips the git hooks. Commit with git and push instead." ;;
    esac
    exit 0 ;;
  Write|Edit|MultiEdit)
    FP="$(field '.get("tool_input",{}).get("file_path","")')"
    case "$FP" in
      */.claude/pipeline.conf)
        NEW="$(field '.get("tool_input",{})')"
        printf '%s' "$NEW" | grep -qE 'CHAPTER_GATES[[:space:]]*=[[:space:]]*\\?"?off' \
          && block "turning CHAPTER_GATES off is the author's call alone — they edit .claude/pipeline.conf by hand." ;;
      */.githooks/*)
        block "the pre-commit hook is the gate itself; change the logic in tools/chapter_gate.py (reviewed like any pipeline change), not the hook." ;;
    esac
    exit 0 ;;
esac

CMD="$(field '.get("tool_input",{}).get("command","")')"
[ -z "$CMD" ] && exit 0
norm="$(printf '%s' "$CMD" | tr '\n' ' ')"

if printf '%s' "$norm" | grep -qE '\bgit\b[^;&|]*\bcommit\b'; then
  printf '%s' "$norm" | grep -qE -- '--no-verify\b' && block "'git commit --no-verify' skips it."
  printf '%s' "$norm" | grep -qE '\bcommit\b[^;&|]*[[:space:]]-[a-zA-Z]*n[a-zA-Z]*([[:space:]]|$)' \
    && ! printf '%s' "$norm" | grep -qE '\bcommit\b[^;&|]*[[:space:]]-[a-zA-Z]*m[a-zA-Z]*n' \
    && block "'git commit -n' skips it."
fi
printf '%s' "$norm" | grep -qE 'core\.hooks[Pp]ath' && ! printf '%s' "$norm" | grep -qE 'core\.hooks[Pp]ath[= ]+\.githooks\b' \
  && block "changing core.hooksPath unhooks it."
printf '%s' "$norm" | grep -qE '(rm|mv|chmod)[^;&|]*\.githooks' && block "removing or disabling .githooks unhooks it."
printf '%s' "$norm" | grep -qE 'CHAPTER_GATES[[:space:]]*=[[:space:]]*"?off' && block "turning CHAPTER_GATES off is the author's call alone."
exit 0
