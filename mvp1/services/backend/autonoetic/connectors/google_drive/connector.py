"""Read-only Google Drive connector for picked files (MVP2 4).

Scope: ``drive.file`` only (docs/connectors/google-drive-checklist.md). The user picks files
with the Google Picker; Google then grants the app those files and nothing else, and the
connector reads only the files it was given.
"""

# Non-sensitive, per-file access to the files the user picks (checklist, "Requested scopes").
DRIVE_FILE_SCOPE = "https://www.googleapis.com/auth/drive.file"
CURSOR_TYPE = "drive_page_token"
