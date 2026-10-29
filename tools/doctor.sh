#!/usr/bin/env bash
# ============================================================================
# doctor.sh — preflight check for the Books pipeline.
#
#   bash tools/doctor.sh                 # check the environment + every book
#   bash tools/doctor.sh books/your-book # check the environment + one book
#
# Tells you whether this checkout is ready to write a book, and what is missing
# if it isn't. Exits non-zero if anything REQUIRED is missing (optional pieces
# are reported as warnings).
# ============================================================================
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET="${1:-}"
FAIL=0
WARN=0

ok ()   { printf '  \033[32mok\033[0m    %s\n' "$1"; }
bad ()  { printf '  \033[31mFAIL\033[0m  %s\n' "$1"; FAIL=$((FAIL+1)); }
warn () { printf '  \033[33mwarn\033[0m  %s\n' "$1"; WARN=$((WARN+1)); }

echo "Books pipeline doctor — $ROOT"
echo
echo "Environment"

# --- Python + modules -------------------------------------------------------
if command -v python3 >/dev/null 2>&1; then ok "python3 $(python3 -V 2>&1 | awk '{print $2}')"
else bad "python3 not found"; fi

python3 -c 'import yaml' 2>/dev/null \
  && ok "pyyaml (STATE.yaml parsing, review context)" \
  || bad "pyyaml missing — pip install -r requirements.txt"

python3 -c 'import reportlab' 2>/dev/null \
  && ok "reportlab (print PDF builds)" \
  || warn "reportlab missing — only needed for print builds"

python3 -c 'import PIL' 2>/dev/null \
  && ok "pillow (cover/image handling)" \
  || warn "pillow missing — only needed for cover work"

python3 -c 'import language_tool_python' 2>/dev/null \
  && ok "language-tool-python (grammar tier 2)" \
  || warn "language-tool-python missing — grammar_check.py tier 1 still gates"

command -v gs >/dev/null 2>&1 \
  && ok "ghostscript $(gs --version 2>/dev/null) (no-ICC print conversion)" \
  || warn "ghostscript missing — needed only for IngramSpark print files"

# --- Pipeline files ---------------------------------------------------------
echo
echo "Pipeline"

EXPECTED=(book-orchestrator book-researcher book-architect book-writer \
  book-evaluator book-editor book-disruptor book-packager \
  entity-tracker continuity-guardian dialogue-polish hook-craft)
missing=()
for a in "${EXPECTED[@]}"; do
  [ -f "$ROOT/.claude/agents/$a.md" ] || missing+=("$a")
done
if [ "${#missing[@]}" -eq 0 ]; then
  ok "all 12 agents committed in .claude/agents/ (dispatchable by name)"
else
  bad "missing agent(s) in .claude/agents/: ${missing[*]}"
fi

hm=0
for a in "${EXPECTED[@]}"; do [ -f "$HOME/.claude/agents/$a.md" ] || hm=$((hm+1)); done
if [ "$hm" -eq 0 ]; then ok "all 12 agents installed in ~/.claude/agents/"
else warn "$hm agent(s) not in ~/.claude/agents — run: bash tools/install.sh"; fi

if [ -f "$ROOT/.claude/pipeline.conf" ]; then
  # shellcheck disable=SC1091
  source "$ROOT/.claude/pipeline.conf"
  ok "pipeline.conf (WORKFLOW_LAW=${WORKFLOW_LAW:-unset}, AGENT_SOURCE=${AGENT_SOURCE:-unset})"
else
  warn "no .claude/pipeline.conf — hooks will use built-in defaults"
fi

for h in session-start.sh enforce-main-law.sh; do
  if [ -f "$ROOT/.claude/hooks/$h" ]; then
    bash -n "$ROOT/.claude/hooks/$h" 2>/dev/null && ok "hook $h (syntax ok)" || bad "hook $h has a syntax error"
  else
    warn "hook $h missing"
  fi
done

for t in new-book.sh new-series.sh review_context.py make_noicc.sh collect_completed.py make_epub.py contradiction_check.py; do
  [ -f "$ROOT/tools/$t" ] && ok "tools/$t" || warn "tools/$t missing"
done

# Every Python tool must at least compile, or it fails at the worst moment.
badpy=""
for f in "$ROOT"/tools/*.py "$ROOT"/books/_template/tools/*.py; do
  [ -e "$f" ] || continue
  python3 -c "import ast,sys; ast.parse(open(sys.argv[1]).read())" "$f" 2>/dev/null \
    || badpy="$badpy $(basename "$f")"
done
[ -z "$badpy" ] && ok "all Python tools parse" || bad "Python syntax errors in:$badpy"

# settings.json is what registers the hooks and the apodictic plugin.
if [ -f "$ROOT/.claude/settings.json" ]; then
  python3 -c "import json,sys; json.load(open(sys.argv[1]))" "$ROOT/.claude/settings.json" 2>/dev/null \
    && ok ".claude/settings.json parses (hooks + plugin registered)" \
    || bad ".claude/settings.json is not valid JSON — hooks will not run"
else
  bad ".claude/settings.json missing — hooks will not run"
fi

# The agents must be well-formed, and every name the orchestrator dispatches must exist.
python3 - "$ROOT" <<'PY'
import os, re, sys, glob
root = sys.argv[1]
G = "  \033[32mok\033[0m    "; B = "  \033[31mFAIL\033[0m  "
names, problems = set(), []
for f in sorted(glob.glob(os.path.join(root, ".claude/agents/*.md"))):
    base = os.path.basename(f)[:-3]
    txt = open(f).read()
    if not txt.startswith("---"):
        problems.append(f"{base}: no frontmatter"); continue
    fm = txt.split("---", 2)[1]
    kv = dict(re.findall(r"^([A-Za-z_]+):\s*(.*)$", fm, re.M))
    names.add(kv.get("name", ""))
    if not kv.get("description"): problems.append(f"{base}: no description (it will not be selectable)")
    if kv.get("name") != base:    problems.append(f"{base}: name is '{kv.get('name')}' but must match the filename")
orch = os.path.join(root, ".claude/agents/book-orchestrator.md")
if os.path.isfile(orch):
    for d in sorted(set(re.findall(r"Dispatch:\s*`?([a-z][a-z-]+)`?", open(orch).read()))):
        if d == "agent-name":      # the doc's own placeholder in the how-to-dispatch example
            continue
        if d not in names:
            problems.append(f"orchestrator dispatches '{d}' but no such agent exists")
if problems:
    for p in problems: print(B + p)
    sys.exit(1)
print(G + f"{len(names)} agents well-formed; every orchestrator dispatch resolves")
PY
[ $? -ne 0 ] && FAIL=$((FAIL+1))

if [ "$(git -C "$ROOT" config core.hooksPath 2>/dev/null)" = ".githooks" ]; then ok "commit gate on (core.hooksPath = .githooks)"
else warn "commit gate NOT wired — run: git config core.hooksPath .githooks (or bash tools/install.sh)"; fi
[ -d "$ROOT/books/_template" ] && ok "books/_template/" || bad "books/_template/ missing — new-book.sh cannot scaffold"
for t in style_check.py grammar_check.py voice_wear_check.py tic_report.py metaphor_check.py rhythm_check.py show_tell_check.py closed_check.py closed_ledger.tsv check_chapter.sh build_pdf.py; do
  [ -f "$ROOT/books/_template/tools/$t" ] || bad "books/_template/tools/$t missing — new books would ship without that gate"
done
[ -d "$ROOT/books/_series-template" ] && ok "books/_series-template/" || warn "books/_series-template/ missing — new-series.sh cannot scaffold"

# --- API keys (optional) ----------------------------------------------------
echo
echo "Cross-model second opinions (optional)"
{ [ -n "${GEMINI_API_KEY:-}" ] || [ -f "$HOME/.gemini_env" ]; } \
  && ok "Gemini key present" || warn "no Gemini key (env or ~/.gemini_env) — /gemini-second-opinion unavailable"
{ [ -n "${XAI_API_KEY:-}" ] || [ -f "$HOME/.grok_env" ]; } \
  && ok "xAI key present" || warn "no xAI key (env or ~/.grok_env) — /grok-second-opinion unavailable"

# --- Books ------------------------------------------------------------------
check_book () {
  local d="$1" name; name="${d#$ROOT/}"
  echo
  echo "Book: $name"

  [ -f "$d/STATE.yaml" ] || { bad "no STATE.yaml — not a book folder"; return; }

  local out
  out="$(python3 - "$d/STATE.yaml" "$name" <<'PY'
import sys, os
try:
    import yaml
except ImportError:
    sys.exit(0)
path, name = sys.argv[1], sys.argv[2]
G = "\033[32mok\033[0m   "; W = "\033[33mwarn\033[0m "; B = "\033[31mFAIL\033[0m "
try:
    st = yaml.safe_load(open(path)) or {}
except Exception as e:
    print(f"  {B} STATE.yaml does not parse: {e}"); sys.exit(1)

proj = st.get("project") or {}
issues = 0

status = str(((st.get("phase") or {}).get("status")) or "")
if "TEMPLATE DEFAULT" in status:
    print(f"  {W} phase.status is still TEMPLATE DEFAULT — stale by definition")
else:
    print(f"  {G} phase.status set")

for key in ("title", "genre", "premise"):
    v = str(proj.get(key) or "")
    if not v or v.startswith("<"):
        print(f"  {W} project.{key} is a placeholder — genre drives every genre-adjusted gate")
        issues += 1
if not issues:
    print(f"  {G} project title/genre/premise filled in")

wf = st.get("word_floor") or {}
if wf.get("manuscript_min_words"):
    print(f"  {G} word floor: {wf['manuscript_min_words']:,} words")
else:
    print(f"  {W} no word_floor.manuscript_min_words")

ser = st.get("series") or {}
if isinstance(ser, dict) and ser.get("name"):
    bible = os.path.join(os.path.dirname(path), ser.get("bible") or "")
    if ser.get("bible") and os.path.isfile(bible):
        print(f"  {G} series: {ser['name']} #{ser.get('position','?')} (bible found)")
    else:
        print(f"  {B} series block names a bible that does not exist: {ser.get('bible')}")
        sys.exit(1)
PY
)"

  local rc=$?
  printf '%s\n' "$out"
  [ "$rc" -ne 0 ] && FAIL=$((FAIL+1))
  WARN=$((WARN + $(printf '%s' "$out" | grep -c 'warn' || true)))

  [ -f "$d/character-bible.md" ] \
    && ok "character-bible.md present" \
    || warn "no character-bible.md — chapter writes are blocked until it exists; run: bash tools/ensure-character-bible.sh ${d#$ROOT/} and populate it (docs/CHARACTER-BIBLE.md)"

  # Voices from lives (author, 2026-10-29): Part A (bible cards) and Part B (whole-book life audit).
  local la
  la="$(python3 "$ROOT/tools/life_audit.py" check "${d#$ROOT/}" 2>/dev/null | grep -E '^[^ ].*PART [AB]' | sed 's/^[^ ]* //')"
  if python3 "$ROOT/tools/life_audit.py" check "${d#$ROOT/}" >/dev/null 2>&1; then
    ok "life audit done (every character card built from a life; whole-book audit current)"
  else
    warn "life audit NOT done — $(printf '%s' "$la" | tr '\n' ';' | sed 's/;$//') — python3 tools/life_audit.py check ${d#$ROOT/}"
  fi

  # The gate kit must match books/_template (chapter commits are refused until it does).
  if python3 "$ROOT/tools/sync_gates.py" --check "$d" >/dev/null 2>&1; then
    ok "gate kit current with books/_template (settings in tools/gate_config.py)"
  else
    bad "gate kit lags books/_template — chapter commits are refused; run: python3 tools/sync_gates.py ${d#$ROOT/}"
  fi
  # Standards the commit gate also enforces: no rulebook gives a character a tic; a small capped allowlist.
  local tl
  tl="$(python3 - "$d" "$ROOT" <<'PY'
import sys; sys.path.insert(0, sys.argv[2] + "/tools")
import os, chapter_gate as g
n = 0
for f in g.RULEBOOKS:
    p = os.path.join(sys.argv[1], f)
    if os.path.exists(p):
        n += len(g.tic_lines(open(p).read()))
print(n)
PY
)"
  [ "${tl:-0}" -eq 0 ] && ok "no rulebook gives a character a tic or device" \
    || warn "$tl rulebook line(s) give a character a tic or device (voice-dna/foundation/character-bible) — the no-tics law; chapter commits are refused until they are rewritten as worldview/syntax/evasion/physicality drawn from each life"
  local al
  al="$(python3 -c "import sys; sys.path.insert(0, '$d/tools'); import gate_config as c; print(len(c.ALLOWLIST))" 2>/dev/null || echo 0)"
  [ "${al:-0}" -le 5 ] && ok "motif allowlist: $al (cap 5)" || bad "motif ALLOWLIST holds $al phrases (cap 5) — tools/gate_config.py; chapter commits are refused"
  if [ -f "$d/ENTITY_STATE.yaml" ]; then
    local oc; oc="$(python3 -c "import sys; sys.path.insert(0, '$ROOT/tools'); import contradiction_check as c; print(c.check_text(open('$d/ENTITY_STATE.yaml').read())[0])" 2>/dev/null || echo 0)"
    [ "${oc:-0}" -eq 0 ] && ok "0 open contradictions" \
      || warn "$oc open contradiction(s) in ENTITY_STATE.yaml — zero allowed; no chapter can be finalized until each is fixed (python3 tools/contradiction_check.py ${d#$ROOT/})"
  fi

  local n; n=$(ls "$d"/manuscript/chapters/chapter-*.md 2>/dev/null | wc -l | tr -d ' ')
  if [ "$n" -gt 0 ]; then
    local w; w=$(cat "$d"/manuscript/chapters/chapter-*.md 2>/dev/null | wc -w | tr -d ' ')
    ok "$n chapter(s), $w words"
  else
    ok "no chapters drafted yet"
  fi
}

if [ -n "$TARGET" ]; then
  check_book "$(cd "$TARGET" && pwd)"
else
  while IFS= read -r d; do
    case "$(basename "$d")" in _template|_series-template|_assets) continue ;; esac
    [ -f "$d/STATE.yaml" ] && check_book "$d"
  done < <(find "$ROOT/books" -mindepth 1 -maxdepth 2 -type d | sort)
fi

echo
if [ "$FAIL" -gt 0 ]; then
  echo "$FAIL problem(s), $WARN warning(s)."
  exit 1
fi
echo "All required checks passed ($WARN warning(s))."
