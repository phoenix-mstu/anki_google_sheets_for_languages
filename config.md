# Google Sheets For Languages — Config

Use **Tools → Add-ons → Google Sheets For Languages → Config** to edit settings through a UI dialog with dropdowns for deck / note type / fields. Raw JSON is also accepted (this file).

Keys:

- **spreadsheet_url** — full URL of the Google Sheet to sync.
- **service_account_json** — the contents of your Google Cloud service-account JSON key, loaded directly from the file you pick in the config dialog and stored here. The service account's email must have edit access to the spreadsheet. Once loaded, the original `.json` file on disk is no longer needed.
- **deck_name** — Anki deck to sync. New notes go here.
- **note_type** — note type used for new notes. Must produce two cards (forward + reverse).
- **field_word** / **field_trans** / **field_example** — names of note-type fields that map to the sheet's `word`, `trans`, `example` columns.
- **back_delay_days** — threshold (in days) for auto-suspending the reverse card. Reverse stays suspended until the forward card's interval reaches this value. Default `10`.
- **tab_prefix** — only sheet tabs whose title starts with this prefix are synced. Default `anki_`.
- **enable_greek_verb_format** — when `true`, a `word` value containing `|`-separated cells (4 or 6 of them) is rendered into a 2×2 or 2×3 HTML table on the front of the card. Used for Greek noun/adjective declensions and verb paradigms. Default `false`.

After editing, run **Tools → Sync with Google Sheets** to apply changes.
