"""Config dialog with dropdowns for deck / note type / fields.

Overrides Anki's default JSON-text config editor. Registered from __init__.py
via mw.addonManager.setConfigAction.
"""

from __future__ import annotations

import json
import os
from typing import List, Optional

from aqt import mw
from aqt.qt import (
    QDialog,
    QVBoxLayout,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QComboBox,
    QSpinBox,
    QCheckBox,
    QPushButton,
    QFileDialog,
    QLabel,
    QDialogButtonBox,
)
from aqt.utils import showWarning

from . import note_type as note_type_mod


_FIELD_PLACEHOLDER = "— pick a note type first —"
_SA_NOT_CONFIGURED = "(not configured)"


def _try_load_sa_file(path: str) -> Optional[dict]:
    """Load and validate a service-account JSON file. Returns the dict, or None if invalid."""
    if not path or not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            info = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(info, dict):
        return None
    if info.get("type") != "service_account":
        return None
    if not info.get("client_email") or not info.get("private_key"):
        return None
    return info


class ConfigDialog(QDialog):
    def __init__(self, addon_name: str, parent=None):
        super().__init__(parent or mw)
        self.addon_name = addon_name
        self.cfg = mw.addonManager.getConfig(addon_name) or {}
        self._sa_info: Optional[dict] = None  # parsed service-account JSON

        self.setWindowTitle("Google Sheets For Languages — Config")
        self.setMinimumWidth(540)

        self._build_ui()
        self._populate()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------
    def _build_ui(self):
        outer = QVBoxLayout(self)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        # Spreadsheet URL
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("https://docs.google.com/spreadsheets/d/…/edit")
        form.addRow("Spreadsheet URL:", self.url_edit)

        # Service account — read JSON from a file once, embed in config
        sa_row = QHBoxLayout()
        self.sa_status = QLabel(_SA_NOT_CONFIGURED)
        sa_browse = QPushButton("Browse…")
        sa_browse.clicked.connect(self._pick_service_account_file)
        sa_row.addWidget(self.sa_status, 1)
        sa_row.addWidget(sa_browse)
        form.addRow("Service account:", sa_row)

        # Deck combo
        self.deck_combo = QComboBox()
        form.addRow("Deck:", self.deck_combo)

        # Note type combo
        self.notetype_combo = QComboBox()
        self.notetype_combo.currentTextChanged.connect(self._repopulate_field_combos)
        form.addRow("Note type:", self.notetype_combo)

        # Field combos
        self.field_word_combo = QComboBox()
        self.field_trans_combo = QComboBox()
        self.field_example_combo = QComboBox()
        form.addRow("Word field:", self.field_word_combo)
        form.addRow("Trans field:", self.field_trans_combo)
        form.addRow("Example field:", self.field_example_combo)

        # Back delay days
        self.delay_spin = QSpinBox()
        self.delay_spin.setRange(0, 365)
        form.addRow("Back card delay (days):", self.delay_spin)

        # Tab prefix
        self.prefix_edit = QLineEdit()
        self.prefix_edit.setPlaceholderText("anki_")
        form.addRow("Sheet tab prefix:", self.prefix_edit)

        # Greek transform toggle
        self.greek_check = QCheckBox(
            "Enable Greek verb-format transform (|-separated cells → HTML table)"
        )
        form.addRow("", self.greek_check)

        outer.addLayout(form)

        # Help note
        help_lbl = QLabel(
            "<i>The service account email (from the JSON file) must have edit "
            "access on the spreadsheet.</i>"
        )
        help_lbl.setWordWrap(True)
        outer.addWidget(help_lbl)

        # Save / Cancel
        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        btns.accepted.connect(self._on_save)
        btns.rejected.connect(self.reject)
        outer.addWidget(btns)

    # ------------------------------------------------------------------
    # Population
    # ------------------------------------------------------------------
    def _populate(self):
        # Defensive: make sure our shipped note type exists. Normally this has
        # already happened on profile_did_open, but if the user uninstalled the
        # note type between then and now, recreate it here.
        note_type_mod.ensure_default_note_type(mw.col)

        self.url_edit.setText(self.cfg.get("spreadsheet_url", ""))

        # Service account: prefer embedded JSON; auto-migrate from legacy path.
        sa_info = self.cfg.get("service_account_json")
        if not (isinstance(sa_info, dict) and sa_info.get("client_email")):
            legacy_path = self.cfg.get("service_account_path", "")
            sa_info = _try_load_sa_file(legacy_path) if legacy_path else None
        if sa_info:
            self._apply_sa_info(sa_info)

        self.delay_spin.setValue(int(self.cfg.get("back_delay_days", 10)))
        self.prefix_edit.setText(self.cfg.get("tab_prefix", "anki_"))
        self.greek_check.setChecked(bool(self.cfg.get("enable_greek_verb_format", False)))

        # Decks
        deck_names = sorted([d.name for d in mw.col.decks.all_names_and_ids()])
        self.deck_combo.addItems(deck_names)
        self._set_combo_text(self.deck_combo, self.cfg.get("deck_name", ""))

        # Note types (triggers _repopulate_field_combos on selection).
        # If cfg has none set, default to the addon's shipped note type.
        notetype_names = sorted([nt.name for nt in mw.col.models.all_names_and_ids()])
        self.notetype_combo.addItems(notetype_names)
        cfg_notetype = self.cfg.get("note_type", "") or note_type_mod.DEFAULT_NOTE_TYPE_NAME
        self._set_combo_text(self.notetype_combo, cfg_notetype)
        # _repopulate_field_combos already fired via currentTextChanged.
        # Restore field selections — fall back to the shipped field names.
        self._set_combo_text(self.field_word_combo,
                             self.cfg.get("field_word", "") or "Front")
        self._set_combo_text(self.field_trans_combo,
                             self.cfg.get("field_trans", "") or "Back")
        self._set_combo_text(self.field_example_combo,
                             self.cfg.get("field_example", "") or "Example")

    def _repopulate_field_combos(self, notetype_name: str):
        # Preserve current selections if possible
        prev = (
            self.field_word_combo.currentText(),
            self.field_trans_combo.currentText(),
            self.field_example_combo.currentText(),
        )
        for combo in (
            self.field_word_combo,
            self.field_trans_combo,
            self.field_example_combo,
        ):
            combo.clear()

        fields = self._fields_for_notetype(notetype_name)
        if not fields:
            for combo in (
                self.field_word_combo,
                self.field_trans_combo,
                self.field_example_combo,
            ):
                combo.addItem(_FIELD_PLACEHOLDER)
            return

        for combo, prev_val in zip(
            (self.field_word_combo, self.field_trans_combo, self.field_example_combo),
            prev,
        ):
            combo.addItems(fields)
            if prev_val in fields:
                combo.setCurrentText(prev_val)

    def _fields_for_notetype(self, notetype_name: str) -> List[str]:
        if not notetype_name:
            return []
        nt = mw.col.models.by_name(notetype_name)
        if not nt:
            return []
        return [fld["name"] for fld in nt["flds"]]

    @staticmethod
    def _set_combo_text(combo: QComboBox, text: str):
        if not text:
            return
        idx = combo.findText(text)
        if idx >= 0:
            combo.setCurrentIndex(idx)

    # ------------------------------------------------------------------
    # Service account
    # ------------------------------------------------------------------
    def _apply_sa_info(self, info: dict):
        self._sa_info = info
        self.sa_status.setText(info.get("client_email", "(missing client_email)"))

    def _pick_service_account_file(self):
        start_dir = os.path.expanduser("~")
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select service account JSON",
            start_dir,
            "JSON files (*.json);;All files (*)",
        )
        if not path:
            return
        info = _try_load_sa_file(path)
        if info is None:
            showWarning(
                f"Could not read {path} as a valid service-account JSON.\n"
                "The file must contain 'type': 'service_account', a 'client_email', and a 'private_key'.",
                title="Invalid service account JSON",
            )
            return
        self._apply_sa_info(info)

    # ------------------------------------------------------------------
    # Save
    # ------------------------------------------------------------------
    def _on_save(self):
        url = self.url_edit.text().strip()
        deck = self.deck_combo.currentText().strip()
        notetype = self.notetype_combo.currentText().strip()
        f_word = self.field_word_combo.currentText().strip()
        f_trans = self.field_trans_combo.currentText().strip()
        f_example = self.field_example_combo.currentText().strip()

        errs = []
        if not url:
            errs.append("Spreadsheet URL is required.")
        if not self._sa_info:
            errs.append("Service account JSON is required — click Browse and pick the file.")
        if not deck:
            errs.append("Deck is required.")
        if not notetype:
            errs.append("Note type is required.")
        for label, val in (("Word", f_word), ("Trans", f_trans), ("Example", f_example)):
            if not val or val == _FIELD_PLACEHOLDER:
                errs.append(f"{label} field is required.")
        if len({f_word, f_trans, f_example}) < 3:
            errs.append("Word, Trans, and Example fields must all be different.")

        if errs:
            showWarning("\n".join(errs), title="Config errors")
            return

        new_cfg = {
            "spreadsheet_url": url,
            "service_account_json": self._sa_info,
            "deck_name": deck,
            "note_type": notetype,
            "field_word": f_word,
            "field_trans": f_trans,
            "field_example": f_example,
            "back_delay_days": int(self.delay_spin.value()),
            "tab_prefix": self.prefix_edit.text().strip() or "anki_",
            "enable_greek_verb_format": self.greek_check.isChecked(),
        }
        mw.addonManager.writeConfig(self.addon_name, new_cfg)
        self.accept()


def open_config_dialog(addon_name: str):
    dlg = ConfigDialog(addon_name, mw)
    dlg.exec()
