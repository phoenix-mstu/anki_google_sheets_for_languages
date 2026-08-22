"""Default note type shipped with the addon.

Created at first profile open so it's already in the user's collection by the
time they open the config dialog. New notes created by the plugin use this
type; existing notes in the target deck are left untouched.
"""

from __future__ import annotations


DEFAULT_NOTE_TYPE_NAME = "Sheets For Languages"
DEFAULT_FIELDS = ["Front", "Back", "Example", "Pronunciation", "Source", "Language", "Grammar Nature", "Theme", "Status", "Notes", "CEFR"]

DEFAULT_TEMPLATES = [
    {
        "name": "FRONT->BACK",
        "qfmt": "{{Front}}",
        "afmt": (
            "{{FrontSide}}\n"
            "<hr id=answer>\n"
            "{{Back}}<br><br>\n"
            "{{Example}}"
            "{{Pronunciation}}"
            "{{CEFR}}"
            "{{Source}}"
        ),
    },
    {
        "name": "BACK->FRONT",
        "qfmt": "{{Back}}",
        "afmt": (
            "{{FrontSide}}\n"
            "<hr id=answer>\n"
            "{{Front}}<br><br>\n"
            "{{Example}}"
            "{{Notes}}"
        ),
    },
]

DEFAULT_CSS = """.card {
    font-family: arial;
    font-size: 20px;
    text-align: center;
    color: black;
    background-color: white;
}

/* === Table styling === */
table {
  border-collapse: collapse;
  width: 100%;
  margin-top: 6px;
}

td {
  border: 1px solid #ccc;
  padding: 6px;
  text-align: center;
  border-radius: 4px;
}

/* Top row → Present tense */
table tr:nth-child(1) td:first-child { background-color: #e0f7fa; }
table tr:nth-child(1) td:last-child  { background-color: #e8f5e9; }

/* Bottom row → Past tense */
table tr:nth-child(2) td:first-child  { background-color: #fff3e0; }
table tr:nth-child(2) td:last-child   { background-color: #ffebee; }

table tr:nth-child(3) td:first-child  { background-color: #ede7f6; }

/* Optional: subtle text tint for contrast */
table td { color: #111; }
"""


def ensure_default_note_type(col):
    """Create the default note type if it doesn't already exist."""
    existing = col.models.by_name(DEFAULT_NOTE_TYPE_NAME)
    if existing:
        return existing

    nt = col.models.new(DEFAULT_NOTE_TYPE_NAME)
    for fname in DEFAULT_FIELDS:
        col.models.add_field(nt, col.models.new_field(fname))

    for spec in DEFAULT_TEMPLATES:
        tpl = col.models.new_template(spec["name"])
        tpl["qfmt"] = spec["qfmt"]
        tpl["afmt"] = spec["afmt"]
        col.models.add_template(nt, tpl)

    nt["css"] = DEFAULT_CSS
    col.models.add(nt)
    return nt
