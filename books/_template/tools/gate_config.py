"""gate_config.py — THIS book's settings for the shared gate scripts.

The gate scripts in this folder (style_check, tic_report, voice_wear_check, metaphor_check, …) are
identical in every book and are kept in step with books/_template by tools/sync_gates.py. Everything
that is specific to this book lives HERE, and only here. Any name defined in this file overrides the
script default of the same name. Delete a setting to fall back to the pipeline default.

The standards themselves (NO TICS, gestures, echoes, and-chains, foreshadowing 0, em-dash cap) are
the pipeline's, not the book's. Loosen one only on an author ruling, and record that ruling in
STATE.yaml next to the change.
"""

# Deliberate OBJECT motifs (never a character's line or habit). At most 5, each capped at 3 uses
# book-wide. A string is capped at 3; ("phrase", N) caps it at N. Mirrored below so every gate agrees.
ALLOWLIST = []

# tic_report: the allowlisted motifs as regexes (exempt from the recurrence gate), plus the proper
# nouns the story cannot avoid (place names, titles, institutions). World terms are NOT motifs.
MOTIFS = []
WORLD_TERMS = []

# tic_report: a narrator's professional reflex (the phrases that file a sight under her trade), capped
# per chapter. Leave empty when the narrator has none.
CREDENTIAL_PATTERNS = []
CREDENTIAL_MAX = 4

# voice_wear_check: the narrator's name for a single-POV book (multi-POV books map chapters in
# feedback/pov-map.txt), the allowlisted motifs again, and book-specific retired phrases.
DEFAULT_POV = None
SELF_REPEAT_ALLOW = []
EXTRA_RETIRED = []

# Optional detector for a habit that has started to form: {"Name": [(label, regex, cap), ...]}.
# It is a detector only. Under the no-tics law no character is GIVEN a device, so caps stay 0-1.
CHARACTER_DEVICES = {}

# Threshold overrides, by argparse dest name. Leave empty to hold the pipeline standard.
#   STYLE_DEFAULTS = {"max_emdash": 4, "max_simile": 4.0, "max_foreshadow": 0}
#   METAPHOR_DEFAULTS = {"max_fig": 6.0, "max_long": 18.0}
STYLE_DEFAULTS = {}
METAPHOR_DEFAULTS = {}
