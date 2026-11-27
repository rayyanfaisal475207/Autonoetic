/**
 * What the extension stores locally, and where (plan §3.5). Later modules fill these records;
 * the storage layer only guarantees their keys, indexes and retention hooks.
 *
 * Nothing about a private page is ever stored: no URL, title or hash.
 */
import type { DBSchema } from 'idb';
import type { Importance, ScoringContext, SyncStatus } from '../contract';
import type { CollectionState, StartingMode } from '../core/consent/machine';
import type { AttentionState, IdleState } from '../core/engagement/intervals';
import type { PrivacyRule } from '../core/privacy/engine';
import type { StarterCategory } from '../core/privacy/starter-list';

// ---- chrome.storage.local (durable, small) ------------------------------------------------

export interface InstallRecord {
  /** Random per install; sent with every event and bound to the device on sign-in. */
  installId: string;
  installedAt: number;
}

export interface ConsentRecord {
  state: CollectionState;
  /** Earliest time activity may be collected (the last Enable). */
  consentEpoch?: number;
  consentVersion?: string;
  startingMode?: StartingMode;
  /** Starter private-list categories in force (all of them unless the user turned some off). */
  starterCategories?: StarterCategory[];
}

export interface AuthRecord {
  refreshToken: string;
  deviceId: string;
  accountEmail: string;
}

/** Last answer of GET /ext/v1/compat. */
export interface CompatRecord {
  supported: boolean;
  minContract: string;
  maxContract: string;
  checkedAt: number;
}

/** The user's privacy rules (M12) and related settings. */
export interface RulesRecord {
  ruleVersion: number;
  rules: PrivacyRule[];
  /** Sites exempted from the starter private list. */
  starterExemptions: string[];
  /** Default mode for unmatched sites; falls back to the onboarding starting mode. */
  defaultMode?: 'metadata_only' | 'full';
  /** Changes from the web app that would loosen privacy, waiting for the user (M15, INV-6). */
  pending?: PendingRuleChange[];
}

export interface PendingRuleChange {
  id: string;
  type: 'add' | 'remove';
  rule: PrivacyRule;
  currentLevel: 'private' | 'metadata_only' | 'full';
}

/** Commands already applied, so a repeated delivery is acknowledged but not applied twice. */
export interface CommandsRecord {
  applied: string[];
}

/** Transport health shown on the status screen (M25). Codes and counts only. */
export interface TransportRecord {
  droppedForCap: number;
  failures: Record<string, number>;
  lastSuccessAt: number | null;
  lastErrorCode: string | null;
  /** The last failed attempt (any item), cleared by the next success: offline, rate limits (M25). */
  lastAttemptError?: { code: string; at: number } | null;
  /** The last items the backend refused for good and that were removed (M25). */
  lastDropped?: { code: string; count: number; at: number } | null;
}

export interface LocalSchema {
  install: InstallRecord;
  transport: TransportRecord;
  commands: CommandsRecord;
  compat: CompatRecord;
  consent: ConsentRecord;
  auth: AuthRecord;
  rules: RulesRecord;
  config: { configVersion: string; value: unknown };
  /** A disconnect in progress or done (M27); removed when collection is enabled again. */
  disconnect: import('../deletion/disconnect').DisconnectRecord;
  /** Deletions the user asked for and their state (M26). Labels and identifiers only, never a URL. */
  deletions: import('../deletion/request').DeletionEntry[];
  /** The last retention run: counts of deleted rows only (M28). */
  retention: { at: number; removed: { activity: number; diagnostics: number; queue: number; tombstones: number } };
  /** Why the user was last signed out; removed at the next sign-in (M25). */
  lastSignOut: { reason: 'user' | 'expired' | 'device_revoked' | 'consent_withdrawn' | 'disconnect'; at: number };
  /** The backend's counts-only status (GET /status), cached briefly (M25). */
  serverStatus: { value: SyncStatus; fetchedAt: number };
  /** Goals, projects and interests as labels and keywords (M19). Removed on sign-out. */
  scoringContext: { etag: string | null; contextVersion: string; value: ScoringContext; fetchedAt: number };
}

// ---- chrome.storage.session (per browser session, worker-only) ----------------------------

export interface TabState {
  urlId?: string;
  visitSessionId?: string;
}

export interface SessionSchema {
  accessToken: { token: string; expiresAt: number };
  tabs: Record<string, TabState>;
  /** Engagement: focus, active tabs, idle state and the open interval (M17). No URL or title. */
  attention: AttentionState;
  /** Local builds only: idle state simulated by the E2E `test/idle` hook, overriding chrome.idle. */
  testIdle: IdleState;
}

// ---- IndexedDB ------------------------------------------------------------------------------

export const DB_NAME = 'autonoetic';

export type PrivacyLevelStored = 'metadata_only' | 'full';
export type ProcessingStateStored = 'metadata_only' | 'eligible' | 'queued' | 'processed' | 'failed';

/** One visit session of one normalized URL. Retention: 30 days (spec §18). */
export interface ActivityRecord {
  url_id: string;
  visit_session_id: string;
  /** UUIDv7 of this session's metadata event, minted when the session opened (M18). */
  event_id?: string;
  domain: string;
  normalized_url: string | null;
  title: string | null;
  first_observed_at: number;
  last_observed_at: number;
  visit_count: number;
  /** Times of the counted visits in this session (recency is computed from them in M20). */
  visit_times: number[];
  engagement_active_s: number;
  is_revisit: boolean;
  privacy_level: PrivacyLevelStored;
  privacy_rule: { scope: 'site' | 'page' | 'default'; rule_version: number; rule_id?: string };
  /** The latest score (M20), exactly as sent on the session's event. */
  importance?: Importance;
  content_version_id: string | null;
  processing_state: ProcessingStateStored;
  deletion_state: 'active' | 'delete_requested' | 'deleted';
  suppressed: boolean;
  /** The user saved the page (Save, M22): F = 100 and always eligible for review. */
  saved?: boolean;
}

export type QueueKind = 'metadata' | 'content' | 'feedback' | 'deletion' | 'disconnect';

/** An authorized event waiting to be sent. Retention: metadata 30 days, content 24 h. */
export interface QueueRecord {
  event_id: string;
  kind: QueueKind;
  payload: unknown;
  /** Privacy level the payload was built under; re-checked before every send (spec §21). */
  privacy_level: PrivacyLevelStored | null;
  url_id: string | null;
  /** Normalized URL, local only, to re-check the privacy decision before sending. */
  page_url: string | null;
  created_at: number;
  expires_at: number;
  attempts: number;
  next_attempt_at: number;
  batch_id: string | null;
  state: 'pending' | 'failed';
  last_error: string | null;
}

/** Blocks re-extraction of deleted content. Stores only identifiers. Retention: 2 years. */
export interface TombstoneRecord {
  key: string;
  kind: 'url' | 'content';
  created_at: number;
  expires_at: number;
}

/** Diagnostics: hashed URLs only, never page text. Retention: 7 days. */
export interface DiagRecord {
  seq?: number;
  at: number;
  event: string;
  url_hash?: string;
  detail?: string;
}

export interface ExtensionDb extends DBSchema {
  activity: {
    key: [string, string];
    value: ActivityRecord;
    indexes: { by_url: string; by_domain: string; by_last_observed: number };
  };
  queue: {
    key: string;
    value: QueueRecord;
    indexes: { by_next_attempt: number; by_expires: number; by_url: string };
  };
  tombstones: {
    key: string;
    value: TombstoneRecord;
    indexes: { by_expires: number };
  };
  diag: {
    key: number;
    value: DiagRecord;
    indexes: { by_at: number };
  };
}

export type StoreName = 'activity' | 'queue' | 'tombstones' | 'diag';
export const STORE_NAMES: readonly StoreName[] = ['activity', 'queue', 'tombstones', 'diag'];
