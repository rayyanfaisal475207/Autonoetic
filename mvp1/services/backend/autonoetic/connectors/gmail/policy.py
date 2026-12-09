"""Gmail's provisional numbers in one versioned place (docs/connectors/gmail-checklist.md).

Values come from settings (so a deployment can change them without code) and are frozen at
MVP 5 after the MVP2 9 calibration; ``POLICY_VERSION`` names the defaults and is recorded with
each sync run, so evidence can say which policy a run used.
"""

from dataclasses import dataclass
from datetime import timedelta

from autonoetic.config import Settings

POLICY_VERSION = "gmail-2026-12-08"

# Quota units per call (checklist, "Limits"; https://developers.google.com/workspace/gmail/api/reference/quota).
UNITS_LABELS_LIST = 1
UNITS_PROFILE = 1
UNITS_MESSAGES_LIST = 5
UNITS_MESSAGE_FULL = 60  # messages.get with format=full (20 with minimal or metadata)
UNITS_MESSAGE_MINIMAL = 20
UNITS_HISTORY_LIST = 2
UNITS_ATTACHMENT = 20
UNITS_WATCH = 100  # users.watch (MVP2 11)
UNITS_STOP = 50  # users.stop


@dataclass(frozen=True)
class GmailPolicy:
    window_days: int = 90
    message_cap: int = 2000
    label_grace: timedelta = timedelta(days=30)
    quota_per_minute: int = 5000
    resync_every: timedelta = timedelta(hours=24)
    list_page_size: int = 500  # messages.list and history.list maximum
    version: str = POLICY_VERSION

    @classmethod
    def from_settings(cls, settings: Settings) -> "GmailPolicy":
        return cls(
            window_days=settings.gmail_window_days,
            message_cap=settings.gmail_message_cap,
            label_grace=timedelta(days=settings.gmail_label_grace_days),
            quota_per_minute=settings.gmail_quota_per_minute,
            resync_every=timedelta(hours=settings.gmail_resync_every_hours),
        )
