"""The user-visible part of the audit log (SEC-11).

``GET /api/v1/audit-events`` lists a user's own audit rows whose action is in ``USER_VISIBLE``,
with the plain-language label given here. Everything else stays internal: sign-ins and
sign-outs, sessions, lockouts, refused requests and webhook checks are security records, and
the audit rows' details and ``ip_hash`` are never returned. The database function
``user_audit_events`` (migration 0060) reads only the signed-in user's rows, because the
application role still cannot read ``audit_log`` itself.
"""

from collections.abc import Mapping
from types import MappingProxyType

USER_VISIBLE: Mapping[str, str] = MappingProxyType(
    {
        # Account and consent
        "account.registered": "Account created",
        "profile.updated": "Profile updated",
        "consent.granted": "Terms or a permission accepted",
        "consent.withdrawn": "Terms or a permission withdrawn",
        "identity.google_linked": "Google sign-in linked",
        "identity.google_unlinked": "Google sign-in unlinked",
        "digest.enabled": "Email digest turned on",
        "digest.disabled": "Email digest turned off",
        "digest.sent": "Email digest sent",
        # Connections and sources
        "connection.connected": "Account connected",
        "connection.reauthorized": "Account reconnected",
        "connection.reauth_required": "A connection needs you to sign in again",
        "connection.disconnected": "Calendar disconnected",
        "connection.drive_disconnected": "Google Drive disconnected",
        "connection.gmail_disconnected": "Gmail disconnected",
        "connection.google_tasks_disconnected": "Google Tasks disconnected",
        "connection.google_contacts_disconnected": "Google Contacts disconnected",
        "connection.contacts_started": "Google Contacts collection started",
        "connection.contacts_stopped": "Google Contacts collection stopped",
        "connection.calendars_selected": "Calendars chosen",
        "connection.drive_files_picked": "Drive files chosen",
        "connection.gmail_labels_selected": "Gmail labels chosen",
        "connection.task_lists_selected": "Task lists chosen",
        "connection.github_repositories_selected": "GitHub repositories chosen",
        "source.permission_changed": "What a source may be used for changed",
        "sync_failures.retried": "Items that couldn't be processed were retried",
        "sync_failures.discarded": "Items that couldn't be processed were discarded",
        # Documents and deletion
        "document.uploaded": "Document uploaded",
        "document.version_added": "New document version uploaded",
        "document.authority_tagged": "Document marked as authoritative",
        "document.deletion_requested": "Document deletion requested",
        "document.deletion_completed": "Document deleted and checked: none of its content is left",
        "document.deletion_incomplete": "Document deletion not finished yet",
        "source.deletion_requested": "Source data deletion requested",
        "source.deletion_completed": "Source data deleted and checked: none of its content is left",
        "source.deletion_incomplete": "Source data deletion not finished yet",
        "deletion.retry_requested": "Deletion retried",
        "chat_session.deleted": "Chat deleted",
        # Memory
        "fact.confirmed": "Fact confirmed",
        "fact.corrected": "Fact corrected",
        "fact.correction_undone": "Fact correction undone",
        "fact.pinned": "Fact pinned",
        "fact.unpinned": "Fact unpinned",
        "fact.deleted": "Fact deleted",
        "entity.deleted": "Person or thing removed from memory",
        "conflict.resolved": "Conflict resolved",
        "observation.corrected": "Observation corrected",
        "observation.suppressed": "Observation hidden",
        "observation.deleted": "Observation deleted",
        "observation.suppression_lifted": "Hidden observations shown again",
        # Goals, commitments and tasks
        "goal.status_changed": "Goal status changed",
        "goal.draft_removed": "Goal draft removed",
        "goal.offer_rejected": "Suggested goal declined",
        "milestone.status_changed": "Milestone status changed",
        "commitment.confirmed": "Commitment confirmed",
        "commitment.status_set": "Commitment status set",
        "commitment.not_mine": "Commitment marked as not yours",
        "commitment.linked": "Commitment linked",
        "commitment.deleted": "Commitment deleted",
        "task.linked": "Task linked",
    }
)

# Never listed, even if a later change adds them to USER_VISIBLE by mistake (a unit test
# checks): records kept for security, not for the user's history.
SECURITY_ONLY = frozenset(
    {
        "session.created",
        "session.revoked",
        "sessions.revoked_others",
        "account.locked",
        "auth.google_rejected",
        "connection.refused",
        "connection.authorization_started",
        "webhook.rejected",
        "source.registered",
        "deletion.graph_verified",
        "feedback.foreign_target",  # a cross-user attempt (R2)
    }
)


def label_of(action: str) -> str | None:
    return USER_VISIBLE.get(action)
