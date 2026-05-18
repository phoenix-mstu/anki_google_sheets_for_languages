"""Google Sheets For Languages — Anki addon entry point.

Adds Tools → Sync with Google Sheets. Sync runs in a background thread
(network I/O) but col mutations happen on Anki's worker thread via QueryOp.
"""

import os
import sys
import traceback

# Vendor lib path — bundled gspread + google-auth + requests live here.
_ADDON_DIR = os.path.dirname(os.path.abspath(__file__))
_LIB_DIR = os.path.join(_ADDON_DIR, "lib")
if _LIB_DIR not in sys.path:
    sys.path.insert(0, _LIB_DIR)

from aqt import mw, gui_hooks
from aqt.qt import QAction, QMessageBox
from aqt.utils import showInfo
from aqt.operations import QueryOp

from . import sync as sync_mod
from . import config_dialog as config_dialog_mod
from . import note_type as note_type_mod


_ADDON_TITLE = "Google Sheets For Languages"


def _load_config() -> dict:
    cfg = mw.addonManager.getConfig(__name__) or {}
    required = [
        "spreadsheet_url", "service_account_json",
        "deck_name", "note_type",
        "field_word", "field_trans", "field_example",
    ]
    missing = [k for k in required if not cfg.get(k)]
    if missing:
        raise RuntimeError(
            "Missing required config keys: " + ", ".join(missing) +
            f".\nOpen Tools → Add-ons → {_ADDON_TITLE} → Config to fill them in."
        )
    sa_info = cfg.get("service_account_json") or {}
    if not isinstance(sa_info, dict) or not sa_info.get("client_email") or not sa_info.get("private_key"):
        raise RuntimeError(
            f"Service account JSON is missing or invalid.\n"
            f"Open Tools → Add-ons → {_ADDON_TITLE} → Config and re-pick the file."
        )
    return cfg


def _do_sync():
    cfg = _load_config()
    return sync_mod.run_full_sync(mw.col, cfg)


def _on_success(result):
    showInfo(str(result), title=_ADDON_TITLE)


def _humanize_error(exc) -> str:
    name = type(exc).__name__
    raw = (str(exc) or repr(exc)).strip()

    if name == "APIError":
        if "[403]" in raw or "permission" in raw.lower():
            sa_email = _try_get_service_account_email()
            extra = (
                f"\n\nService-account email to share with:\n  {sa_email}"
                if sa_email else ""
            )
            return (
                "Permission denied (403).\n\n"
                "The service account doesn't have access to this spreadsheet. "
                "Open the sheet in your browser → Share → paste the service-account "
                "email below and give it Editor access." + extra
            )
        if "[404]" in raw:
            return (
                "Spreadsheet not found (404).\n\n"
                "Check the Spreadsheet URL in the addon config."
            )
        if "Sheets API has not been used" in raw or "has not been enabled" in raw:
            return (
                "The Google Sheets API isn't enabled for this project.\n\n"
                "Go to Google Cloud Console → APIs & Services → Library, "
                "search for 'Google Sheets API', click Enable."
            )
        return f"Google Sheets API error:\n{raw}"

    if name in ("FileNotFoundError", "RuntimeError"):
        return raw

    return f"{name}: {raw}"


def _try_get_service_account_email() -> str:
    try:
        cfg = mw.addonManager.getConfig(__name__) or {}
        info = cfg.get("service_account_json") or {}
        if isinstance(info, dict):
            return info.get("client_email", "") or ""
    except Exception:
        pass
    return ""


def _on_failure(exc):
    msg = _humanize_error(exc)
    tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    box = QMessageBox(mw)
    box.setIcon(QMessageBox.Icon.Warning)
    box.setWindowTitle(f"{_ADDON_TITLE} — sync failed")
    box.setText(msg)
    box.setDetailedText(tb)
    box.setStandardButtons(QMessageBox.StandardButton.Ok)
    box.exec()


def _trigger_sync():
    op = QueryOp(
        parent=mw,
        op=lambda col: _do_sync(),
        success=_on_success,
    )
    op.failure(_on_failure)
    op.with_progress(label="Syncing with Google Sheets…").run_in_background()


def _open_config():
    config_dialog_mod.open_config_dialog(__name__)


def _add_menu():
    action = QAction("Sync with Google Sheets", mw)
    action.triggered.connect(_trigger_sync)
    mw.form.menuTools.addAction(action)


def _on_profile_did_open():
    note_type_mod.ensure_default_note_type(mw.col)


_add_menu()
mw.addonManager.setConfigAction(__name__, _open_config)
gui_hooks.profile_did_open.append(_on_profile_did_open)
