"""Google Sheets ↔ Anki sync, native mw.col edition.

Mirrors the standalone `sync.py` but uses Anki's bundled Python API instead of
AnkiConnect. Called by `__init__.py` via QueryOp.
"""

from __future__ import annotations

import re
from typing import List, Dict, Tuple, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from anki.cards import Card
    from anki.notes import Note

# ==========================
# CONSTANTS (sheet schema)
# ==========================
REQUIRED_HEADERS = [
    "note_id", "word", "trans", "example", "tags",
    "man_fw_sus", "man_bw_sus",
    "fw_int", "bw_int",
    "fw_lapses", "bw_lapses",
    "fw_ease", "bw_ease",
    "fw_is_sus", "bw_is_sus", "rev_auto_sus"
]

ORD_FW = 0
ORD_BW = 1


# ==========================
# Anki helpers (native API)
# ==========================
def to_days(interval: int, ctype: int) -> float:
    if ctype == 2:
        return float(interval)
    return float(interval) / 86400.0


def get_cards_by_deck(col, deck: str) -> List[Card]:
    card_ids = col.find_cards(f'deck:"{deck}"')
    return [col.get_card(cid) for cid in card_ids]


def get_field_value(col, note: Note, field_name: str) -> str:
    nt = note.note_type()
    for i, fld in enumerate(nt["flds"]):
        if fld["name"] == field_name:
            return note.fields[i]
    return ""


def set_field_value(col, note: Note, field_name: str, value: str) -> bool:
    nt = note.note_type()
    for i, fld in enumerate(nt["flds"]):
        if fld["name"] == field_name:
            if note.fields[i] != value:
                note.fields[i] = value
                return True
            return False
    return False


def create_note(col, deck_name: str, note_type_name: str,
                fields: Dict[str, str], tags: List[str]) -> int:
    nt = col.models.by_name(note_type_name)
    if not nt:
        raise RuntimeError(f"Note type not found: {note_type_name}")
    deck = col.decks.by_name(deck_name)
    if not deck:
        raise RuntimeError(f"Deck not found: {deck_name}")

    note = col.new_note(nt)
    for field_name, value in fields.items():
        set_field_value(col, note, field_name, value)
    note.tags = list(tags)
    col.add_note(note, deck["id"])
    return note.id


# ==========================
# Google Sheets helpers
# ==========================
def open_gsheet(url: str, service_account_info: dict):
    import gspread
    from google.oauth2.service_account import Credentials

    scopes = ["https://www.googleapis.com/auth/spreadsheets"]
    creds = Credentials.from_service_account_info(service_account_info, scopes=scopes)
    gc = gspread.authorize(creds)
    return gc.open_by_url(url)


def read_sheet(ws) -> Tuple[List[str], List[Dict]]:
    rows = ws.get_all_records(default_blank="")
    headers = [h.strip() for h in ws.row_values(1)]
    missing = [h for h in REQUIRED_HEADERS if h not in headers]
    if missing:
        headers += missing
        ws.update([headers], "A1")
    out = []
    for r in rows:
        for h in headers:
            if h not in r:
                r[h] = ""
        out.append(r)
    return headers, out


def write_sheet(ws, headers: List[str], rows: List[Dict]):
    values = [headers]
    for r in rows:
        values.append([r.get(h, "") for h in headers])
    ws.clear()
    ws.update(values, "A1")


def bool_from_cell(v) -> bool:
    return str(v).strip().lower() in ("true", "1", "yes", "y")


def to_cell_bool(v: bool):
    return 1 if v else ""


# ==========================
# Core sync logic
# ==========================
def rows_to_by_note(rows: List[Dict]) -> Dict[str, Dict]:
    by_note = {}
    for r in rows:
        nid = str(r.get("note_id", "")).strip()
        if nid:
            by_note[nid] = r
    return by_note


def ensure_defaults(row: Dict):
    for k in REQUIRED_HEADERS:
        row.setdefault(k, "")
    row["man_fw_sus"] = to_cell_bool(bool_from_cell(row.get("man_fw_sus", "")))
    row["man_bw_sus"] = to_cell_bool(bool_from_cell(row.get("man_bw_sus", "")))


SPLIT_BAR = re.compile(r'\s*\|\s*')


def greek_verb_format_transform(front: str) -> str:
    """Greek-specific: render `|`-separated cells into a 2x2 or 2x3 HTML table.

    Used for noun/adjective declensions and verb paradigms. Opt-in via the
    `enable_greek_verb_format` config flag.
    """
    s = front.strip()
    parts = [p.strip() for p in SPLIT_BAR.split(s)]

    if len(parts) == 4:
        a, b, c, d = parts
        return (
            "<table>"
            f"<tr><td>{a}</td> <td>{b}</td> </tr>"
            f"<tr><td>{c}</td> <td>{d}</td> </tr>"
            "</table>"
        )

    if len(parts) == 6:
        a, b, c, d, e, f = parts
        return (
            "<table>"
            f"<tr><td>{a}</td> <td>{b}</td> </tr>"
            f"<tr><td>{c}</td> <td>{d}</td> </tr>"
            f"<tr><td>{e}</td> <td>{f}</td> </tr>"
            "</table>"
        )

    return front


def build_fields_from_row(row: Dict, fields_map: Dict[str, str],
                          enable_greek_verb_format: bool) -> Dict[str, str]:
    word_raw = str(row.get("word", ""))
    word_val = greek_verb_format_transform(word_raw) if enable_greek_verb_format else word_raw
    return {
        fields_map["word"]: word_val,
        fields_map["trans"]: str(row.get("trans", "")),
        fields_map["example"]: str(row.get("example", "")),
    }


def normalize_tags_cell(cell) -> List[str]:
    parts = [t.strip() for t in str(cell).split(",")]
    return [t for t in parts if t]


def sync_sheet(col, ws, note_tab_map: Dict[str, str], first_tab_title: str,
               cfg: Dict):
    deck_name = cfg["deck_name"]
    note_type_name = cfg["note_type"]
    fields_map = {
        "word": cfg["field_word"],
        "trans": cfg["field_trans"],
        "example": cfg["field_example"],
    }
    back_delay_days = cfg["back_delay_days"]
    enable_greek_verb_format = cfg.get("enable_greek_verb_format", False)

    headers, rows = read_sheet(ws)
    for r in rows:
        ensure_defaults(r)

    # ---- Pull from Anki (all cards in deck)
    cards = get_cards_by_deck(col, deck_name)
    note_map: Dict[int, Dict[int, Card]] = {}
    for c in cards:
        note_map.setdefault(c.nid, {})[c.ord] = c

    note_ids = list(note_map.keys())
    notes_by_id: Dict[int, Note] = {nid: col.get_note(nid) for nid in note_ids}

    row_map = rows_to_by_note(rows)

    # ---- Add missing rows from Anki (respect per-tab ownership)
    for nid in note_ids:
        nid_str = str(nid)
        assigned_tab = note_tab_map.get(nid_str)
        if nid_str in row_map:
            continue
        if assigned_tab and assigned_tab != ws.title:
            continue
        if assigned_tab is None and ws.title != first_tab_title:
            continue

        pair = note_map.get(nid, {})
        if ORD_FW not in pair or ORD_BW not in pair:
            continue

        note = notes_by_id[nid]
        word_val = get_field_value(col, note, fields_map["word"])
        trans_val = get_field_value(col, note, fields_map["trans"])
        ex_val = get_field_value(col, note, fields_map["example"])
        tags_cell = ", ".join(note.tags)
        c_fw = pair[ORD_FW]
        c_bw = pair[ORD_BW]
        fw_ivl = int(round(to_days(c_fw.ivl, c_fw.type)))
        bw_ivl = int(round(to_days(c_bw.ivl, c_bw.type)))
        fw_is_sus = (c_fw.queue == -1)
        bw_is_sus = (c_bw.queue == -1)

        new_row = {
            "note_id": nid_str,
            "word": word_val,
            "trans": trans_val,
            "example": ex_val,
            "tags": tags_cell,
            "man_fw_sus": "",
            "man_bw_sus": "",
            "fw_int": str(fw_ivl),
            "bw_int": str(bw_ivl),
            "fw_is_sus": to_cell_bool(fw_is_sus),
            "bw_is_sus": to_cell_bool(bw_is_sus),
            "rev_auto_sus": ""
        }
        rows.append(new_row)
        row_map[nid_str] = new_row
        note_tab_map[nid_str] = ws.title

    # ---- Create notes from new sheet rows (Sheet → Anki), and claim this tab
    created_any = False
    for idx, r in enumerate(rows):
        if str(r.get("note_id", "")).strip():
            continue
        word = str(r.get("word", "")).strip()
        trans = str(r.get("trans", "")).strip()
        if not (word and trans):
            continue
        new_fields = build_fields_from_row(r, fields_map, enable_greek_verb_format)
        tags = normalize_tags_cell(r.get("tags", ""))
        nid = create_note(col, deck_name, note_type_name, new_fields, tags)
        r["note_id"] = str(nid)
        note_tab_map[r["note_id"]] = ws.title
        created_any = True

    if created_any:
        cards = get_cards_by_deck(col, deck_name)
        note_map.clear()
        for c in cards:
            note_map.setdefault(c.nid, {})[c.ord] = c
        note_ids = list(note_map.keys())
        notes_by_id = {nid: col.get_note(nid) for nid in note_ids}
        row_map = rows_to_by_note(rows)

    # ==========================
    # Push Sheet edits to Anki
    # ==========================
    to_suspend_cards: List[int] = []
    to_unsuspend_cards: List[int] = []
    desired_fw_sus: Dict[int, bool] = {}
    desired_bw_sus: Dict[int, bool] = {}

    for r in rows:
        nid_str = str(r.get("note_id", "")).strip()
        if not nid_str:
            continue
        if note_tab_map.get(nid_str) != ws.title:
            continue

        nid = int(nid_str)
        pair = note_map.get(nid, {})
        c_fw = pair.get(ORD_FW)
        c_bw = pair.get(ORD_BW)
        if not (c_fw and c_bw):
            continue

        note = notes_by_id.get(nid)
        if note is None:
            continue

        # fields update (diff)
        desired_fields = build_fields_from_row(r, fields_map, enable_greek_verb_format)
        changed = False
        for field_name, new_val in desired_fields.items():
            if set_field_value(col, note, field_name, str(new_val)):
                changed = True

        # tag updates
        desired_tags = normalize_tags_cell(r.get("tags", ""))
        cur_norm = {t.lower(): t for t in note.tags}
        des_norm = {t.lower(): t for t in desired_tags}
        if set(cur_norm.keys()) != set(des_norm.keys()):
            new_tag_list: List[str] = []
            for k, original in des_norm.items():
                new_tag_list.append(original)
            note.tags = new_tag_list
            changed = True

        if changed:
            col.update_note(note)

        # manual suspension flags
        fw_is_sus_now = (c_fw.queue == -1)
        bw_is_sus_now = (c_bw.queue == -1)
        man_fw = bool_from_cell(r.get("man_fw_sus", ""))
        man_bw = bool_from_cell(r.get("man_bw_sus", ""))

        desired_fw_sus[nid] = fw_is_sus_now
        desired_bw_sus[nid] = bw_is_sus_now

        if man_fw:
            if not fw_is_sus_now:
                to_suspend_cards.append(c_fw.id)
            if not bw_is_sus_now:
                to_suspend_cards.append(c_bw.id)
            desired_fw_sus[nid] = True
            desired_bw_sus[nid] = True
        else:
            if fw_is_sus_now:
                to_unsuspend_cards.append(c_fw.id)
            desired_fw_sus[nid] = False

            if man_bw:
                if not bw_is_sus_now:
                    to_suspend_cards.append(c_bw.id)
                desired_bw_sus[nid] = True

    # ---- Gating logic (only for notes owned by this tab)
    for r in rows:
        nid_str = str(r.get("note_id", "")).strip()
        if not nid_str:
            continue
        if note_tab_map.get(nid_str) != ws.title:
            continue

        nid = int(nid_str)
        pair = note_map.get(nid, {})
        c_fw = pair.get(ORD_FW)
        c_bw = pair.get(ORD_BW)
        if not (c_fw and c_bw):
            continue

        note = notes_by_id.get(nid)
        if note is None:
            continue

        fw_ivl_days = int(round(to_days(c_fw.ivl, c_fw.type)))
        bw_ivl_days = int(round(to_days(c_bw.ivl, c_bw.type)))

        fw_lapses = c_fw.lapses
        bw_lapses = c_bw.lapses
        fw_ease = c_fw.factor
        bw_ease = c_bw.factor

        man_fw = bool_from_cell(r.get("man_fw_sus", ""))
        man_bw = bool_from_cell(r.get("man_bw_sus", ""))

        threshold_days = back_delay_days

        cur_des_bw = desired_bw_sus.get(nid, (c_bw.queue == -1))

        if man_fw:
            rev_auto_sus = False
        elif man_bw:
            rev_auto_sus = False
        elif fw_ivl_days < threshold_days and bw_ivl_days < threshold_days:
            if not cur_des_bw:
                to_suspend_cards.append(c_bw.id)
            desired_bw_sus[nid] = True
            rev_auto_sus = True
        else:
            if cur_des_bw:
                to_unsuspend_cards.append(c_bw.id)
            desired_bw_sus[nid] = False
            rev_auto_sus = False

        r["fw_int"] = fw_ivl_days
        r["bw_int"] = bw_ivl_days
        r["fw_lapses"] = fw_lapses
        r["bw_lapses"] = bw_lapses
        r["fw_ease"] = fw_ease
        r["bw_ease"] = bw_ease
        r["fw_is_sus"] = to_cell_bool(desired_fw_sus.get(nid, (c_fw.queue == -1)))
        r["bw_is_sus"] = to_cell_bool(desired_bw_sus.get(nid, (c_bw.queue == -1)))
        r["rev_auto_sus"] = to_cell_bool(rev_auto_sus)

    if to_suspend_cards:
        col.sched.suspend_cards(list(set(to_suspend_cards)))
    if to_unsuspend_cards:
        col.sched.unsuspend_cards(list(set(to_unsuspend_cards)))

    write_sheet(ws, headers, rows)


def init_default_tab(sh, tab_prefix: str):
    """Create a default sync tab with required headers."""
    title = tab_prefix + "default"
    ws = sh.add_worksheet(title=title, rows=100, cols=max(len(REQUIRED_HEADERS), 26))
    ws.update([REQUIRED_HEADERS], "A1")
    return ws


def run_full_sync(col, cfg: Dict):
    """Open the spreadsheet, walk all anki_* tabs, sync each."""
    sh = open_gsheet(cfg["spreadsheet_url"], cfg["service_account_json"])
    tab_prefix = cfg.get("tab_prefix", "anki_").lower()

    note_tab_map: Dict[str, str] = {}
    tabs = []
    for ws in sh.worksheets():
        title = ws.title.strip()
        if not title.lower().startswith(tab_prefix):
            continue
        tabs.append(ws)
        _, rows = read_sheet(ws)
        for r in rows:
            nid = str(r.get("note_id", "")).strip()
            if not nid:
                continue
            if nid in note_tab_map and note_tab_map[nid] != title:
                raise RuntimeError(
                    f"note_id {nid} appears in two tabs: "
                    f"'{note_tab_map[nid]}' and '{title}'. Resolve and retry."
                )
            note_tab_map[nid] = title

    created_default = False
    if not tabs:
        ws = init_default_tab(sh, tab_prefix)
        tabs.append(ws)
        created_default = True

    first_tab_title = tabs[0].title
    for ws in tabs:
        sync_sheet(col, ws, note_tab_map, first_tab_title, cfg)

    msg = f"Synced {len(tabs)} tab(s)."
    if created_default:
        msg = f"Created tab '{first_tab_title}' with default schema. " + msg
    return msg
