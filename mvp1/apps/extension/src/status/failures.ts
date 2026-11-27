/**
 * Failures, in words, with one safe action each (plan module M25; extension spec §21). Pure.
 *
 * Every failure the extension can be in is derived here from local state (and the backend's
 * counts-only status), most severe first. The popup shows the first as one banner; the Status tab
 * shows all. Actions only ever retry, sign in again, re-grant a permission the user already chose,
 * or update: no failure path suggests or makes collection broader.
 */

export type FailureAction = 'retry' | 'sign_in' | 'grant_permission' | 'update' | 'none';

export type FailureKind =
  | 'update_required'
  | 'device_revoked'
  | 'consent_withdrawn'
  | 'session_expired'
  | 'queue_failed'
  | 'offline'
  | 'server_error'
  | 'permission_missing'
  | 'rate_limited'
  | 'send_failed'
  | 'items_rejected'
  | 'deletion_failed'
  | 'deletion_incomplete'
  | 'disconnect_pending'
  | 'queue_dropped'
  | 'server_rejected'
  | 'processing_failed'
  | 'server_processing_failed';

export interface Failure {
  kind: FailureKind;
  /** 5 = collection or sending has stopped … 1 = informational. */
  severity: 1 | 2 | 3 | 4 | 5;
  title: string;
  message: string;
  action: FailureAction;
  /** Origins to ask for again (grant_permission only). */
  origins?: string[];
}

export interface ServerStatusInput {
  rejected_last_24h?: number;
  content_failed?: number;
  failures?: { code: string; count: number }[];
}

export interface StatusInput {
  updateRequired: boolean;
  signedIn: boolean;
  /** Why the user was last signed out, while still signed out. */
  lastSignOut: 'user' | 'expired' | 'device_revoked' | 'consent_withdrawn' | 'disconnect' | null;
  /** The last failed attempt to send, cleared by the next success. */
  lastAttemptError: { code: string; at: number } | null;
  /** The last items refused for good and removed, if within the last 24 hours. */
  lastDropped?: { code: string; count: number } | null;
  queue: { pending: number; failed: number };
  droppedForCap: number;
  /** Extraction failures (sessions in state `failed`). */
  processingFailed: number;
  /** Deletion requests that gave up after all retries. */
  deletionsFailed: number;
  /** Deletions the backend reported as partially failed (M26). */
  deletionsIncomplete?: number;
  /** A disconnect done locally that has not reached the account yet (M27). */
  disconnectPending?: boolean;
  /** Full processing the user chose that Chrome no longer allows (origins to ask for again). */
  permissionMissing: string[];
  server: ServerStatusInput | null;
}

const plural = (n: number, one: string, many: string) => (n === 1 ? one : many.replace('#', String(n)));

const OFFLINE = new Set(['network_error', 'service_unavailable', 'unavailable', 'timeout']);
const SERVER = new Set(['server_error', 'unexpected_error', 'invalid_response', 'internal_error']);

export function deriveFailures(i: StatusInput): Failure[] {
  const out: Failure[] = [];
  const add = (f: Failure) => out.push(f);

  if (i.updateRequired) {
    add({
      kind: 'update_required',
      severity: 5,
      title: 'Update required',
      message: 'This version of Autonoetic can no longer send data, so nothing is being sent. Update the extension to continue.',
      action: 'update',
    });
  }
  if (!i.signedIn && i.lastSignOut === 'device_revoked') {
    add({
      kind: 'device_revoked',
      severity: 5,
      title: 'This browser was disconnected',
      message: 'Your account no longer accepts data from this browser, so collection stopped and unsent items were removed. Sign in again to reconnect.',
      action: 'sign_in',
    });
  }
  if (!i.signedIn && i.lastSignOut === 'consent_withdrawn') {
    add({
      kind: 'consent_withdrawn',
      severity: 5,
      title: 'Consent was withdrawn',
      message: 'Consent for collection was withdrawn in your account, so collection stopped and unsent items were removed. Sign in again if you want to start over.',
      action: 'sign_in',
    });
  }
  if (!i.signedIn && i.lastSignOut === 'expired') {
    add({
      kind: 'session_expired',
      severity: 4,
      title: 'Signed out',
      message: 'Your session ended, so collection stopped. Nothing was lost. Sign in again to continue.',
      action: 'sign_in',
    });
  }
  if (i.queue.failed > 0) {
    add({
      kind: 'queue_failed',
      severity: 4,
      title: plural(i.queue.failed, 'An item could not be sent', '# items could not be sent'),
      message: 'They were tried 5 times. Retry now; if they still fail they are removed when they expire, never sent anywhere else.',
      action: 'retry',
    });
  }
  const code = i.lastAttemptError?.code ?? null;
  if (code && OFFLINE.has(code)) {
    add({
      kind: 'offline',
      severity: 3,
      title: 'Can’t reach Autonoetic',
      message: `${plural(i.queue.pending, 'One item is', '# items are')} waiting on this device and will be sent automatically when the connection is back.`,
      action: 'retry',
    });
  } else if (code && SERVER.has(code)) {
    add({
      kind: 'server_error',
      severity: 3,
      title: 'Autonoetic had a problem receiving data',
      message: 'Items stay on this device and are retried automatically.',
      action: 'retry',
    });
  } else if (code === 'rate_limited') {
    add({
      kind: 'rate_limited',
      severity: 2,
      title: 'Sending is slowed down',
      message: 'Autonoetic asked this browser to wait. Items are sent automatically a little later.',
      action: 'retry',
    });
  } else if (code) {
    add({
      kind: 'send_failed',
      severity: 2,
      title: 'Some items were not accepted yet',
      message: 'Autonoetic did not accept them this time. They stay on this device and are retried automatically.',
      action: 'retry',
    });
  }
  if (i.lastDropped && i.lastDropped.count > 0) {
    add({
      kind: 'items_rejected',
      severity: 2,
      title: plural(i.lastDropped.count, 'An item was refused and removed', '# items were refused and removed'),
      message: 'Autonoetic could not accept them (for example, they were too large or not in the expected form), so they were removed from this device. Nothing else changed.',
      action: 'none',
    });
  }
  if (i.permissionMissing.length > 0) {
    add({
      kind: 'permission_missing',
      severity: 3,
      title: 'Page access is missing',
      message: 'You chose full processing for some sites, but Chrome does not allow reading them, so they are kept as metadata only. Grant access to restore your choice.',
      action: 'grant_permission',
      origins: [...i.permissionMissing],
    });
  }
  if (i.deletionsFailed > 0) {
    add({
      kind: 'deletion_failed',
      severity: 3,
      title: 'A deletion request could not be sent',
      message: 'The data is already removed from this browser. Retry to remove it from your account too.',
      action: 'retry',
    });
  }
  if (i.disconnectPending) {
    add({
      kind: 'disconnect_pending',
      severity: 4,
      title: 'Disconnecting',
      message: 'This browser has already stopped collecting. Your account will be told as soon as it can be reached.',
      action: 'retry',
    });
  }
  if ((i.deletionsIncomplete ?? 0) > 0) {
    add({
      kind: 'deletion_incomplete',
      severity: 3,
      title: 'A deletion did not finish in your account',
      message: 'It is removed from this browser, but some of it is still in your account. Open Settings, Delete, to retry it.',
      action: 'none',
    });
  }
  if (i.droppedForCap > 0) {
    add({
      kind: 'queue_dropped',
      severity: 2,
      title: plural(i.droppedForCap, 'An older item was dropped', '# older items were dropped'),
      message: 'The queue on this device was full for a long time, so the oldest metadata-only items were removed. Nothing else changed.',
      action: 'none',
    });
  }
  const rejected = i.server?.rejected_last_24h ?? 0;
  if (rejected > 0) {
    add({
      kind: 'server_rejected',
      severity: 2,
      title: plural(rejected, 'An item was rejected in the last 24 hours', '# items were rejected in the last 24 hours'),
      message: 'Autonoetic did not accept them (for example, they were collected before your latest consent). They will not be retried.',
      action: 'none',
    });
  }
  if (i.processingFailed > 0) {
    add({
      kind: 'processing_failed',
      severity: 1,
      title: plural(i.processingFailed, 'A page could not be read', '# pages could not be read'),
      message: 'Their text could not be extracted. Their visits are still kept.',
      action: 'none',
    });
  }
  const contentFailed = i.server?.content_failed ?? 0;
  if (contentFailed > 0) {
    add({
      kind: 'server_processing_failed',
      severity: 1,
      title: plural(contentFailed, 'A page failed processing in your account', '# pages failed processing in your account'),
      message: 'Autonoetic could not process their text. Their visits are still kept.',
      action: 'none',
    });
  }
  // Most severe first; the order above breaks ties.
  return out.map((f, index) => ({ f, index })).sort((a, b) => b.f.severity - a.f.severity || a.index - b.index).map(({ f }) => f);
}
