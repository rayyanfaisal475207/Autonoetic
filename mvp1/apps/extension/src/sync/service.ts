/**
 * Configuration, rule synchronization and the command channel (plan module M15).
 *
 * - Config: GET /config (weights, bands, limits; one `config_version`) after sign-in, at
 *   startup and every 6 hours. Tuning and freezing happen centrally.
 * - Rules: every local rule change is PUT to /privacy-rules (except private page rules, whose
 *   pattern is a private address). The extension stays the enforcement point.
 * - Commands: GET /commands every minute and when the popup opens. Each command is applied once
 *   and acknowledged once; a repeated delivery is acknowledged again but not re-applied.
 *   Remote rule updates may only tighten privacy automatically; loosening waits for the user.
 */
import { assertValid, validators, type Command, type CommandList, type Config } from '../contract';
import type { AuthService } from '../auth';
import type { ConsentService } from '../consent/service';
import { toIso, type Clock } from '../core/clock';
import { decide } from '../core/privacy/engine';
import { normalizeUrl } from '../core/normalize';
import type { PrivacyGate } from '../privacy/gate';
import { applyRemoteMerge, getRules } from '../privacy/rules-store';
import { local, purgeWhere } from '../storage';
import { planMerge, shareableRules, type RemoteRule } from './remote-rules';

export const CONFIG_PERIOD_MINUTES = 6 * 60;
export const COMMANDS_PERIOD_MINUTES = 1;
const APPLIED_MEMORY = 200;

export interface SyncDeps {
  auth: Pick<AuthService, 'authorized' | 'status' | 'signOut'>;
  consent: ConsentService;
  gate: PrivacyGate;
  clock: Clock;
  log?: (message: string, error?: unknown) => void;
  /** Called when a fetched config has a new config_version. */
  onConfigChanged?: (config: Config) => Promise<void>;
  /** A disconnect command: run the disconnect flow for its choice (M27). */
  onDisconnectCommand?: (choice: NonNullable<Command['choice']>) => Promise<void>;
}

export class SyncService {
  constructor(private readonly deps: SyncDeps) {}

  private async signedIn(): Promise<boolean> {
    return (await this.deps.auth.status()).signedIn;
  }

  async fetchConfig(): Promise<Config | null> {
    if (!(await this.signedIn())) return null;
    const { data } = await this.deps.auth.authorized({ method: 'GET', path: '/ext/v1/config', validate: validators.validateConfig });
    const config = data as Config;
    const previous = await local.get('config');
    await local.set('config', { configVersion: config.config_version, value: config });
    if (previous?.configVersion !== config.config_version) await this.deps.onConfigChanged?.(config);
    return config;
  }

  /** PUT the current rules. Private page rules stay on this device. */
  async pushRules(): Promise<boolean> {
    if (!(await this.signedIn())) return false;
    const rules = await getRules();
    const body = assertValid(
      validators.validatePrivacyRuleSet,
      {
        rule_version: rules.ruleVersion,
        rules: shareableRules(rules.rules).map((r) => ({
          rule_id: r.id,
          scope: r.scope,
          pattern_normalized: r.pattern,
          level: r.level,
          origin: r.origin,
          author: r.author,
          updated_at: toIso(r.updatedAt),
        })),
      },
      'PrivacyRuleSet',
    );
    await this.deps.auth.authorized({ method: 'PUT', path: '/ext/v1/privacy-rules', body });
    return true;
  }

  /** Pull and apply pending commands. Returns the commands applied this time. */
  async pollCommands(): Promise<string[]> {
    if (!(await this.signedIn())) return [];
    const { data } = await this.deps.auth.authorized({ method: 'GET', path: '/ext/v1/commands', validate: validators.validateCommandList });
    const applied: string[] = [];
    for (const command of (data as CommandList).commands) {
      const record = (await local.get('commands')) ?? { applied: [] };
      let status: 'applied' | 'rejected' = 'applied';
      let detail: string | undefined;
      if (!record.applied.includes(command.command_id)) {
        try {
          await this.apply(command);
          applied.push(command.type);
        } catch (error) {
          status = 'rejected';
          detail = error instanceof Error ? error.message.slice(0, 180) : 'could not apply';
          this.deps.log?.(`command ${command.type} failed`, error);
        }
        await local.set('commands', { applied: [...record.applied, command.command_id].slice(-APPLIED_MEMORY) });
      }
      if (command.type === 'revoke' || command.type === 'disconnect') {
        // Credentials are gone: the acknowledgement is implied by the revocation itself.
        continue;
      }
      await this.deps.auth.authorized({
        method: 'POST',
        path: `/ext/v1/commands/${command.command_id}/ack`,
        body: { command_id: command.command_id, status, ...(detail ? { detail } : {}) },
      });
    }
    return applied;
  }

  private async apply(command: Command): Promise<void> {
    switch (command.type) {
      case 'pause_collection': {
        if ((await this.deps.consent.get()).state === 'enabled') await this.deps.consent.apply({ type: 'pause' });
        return;
      }
      case 'purge_queue':
        await purgeWhere('queue', () => true);
        return;
      case 'update_rules':
        await this.mergeRemote((command.rules?.rules ?? []) as RemoteRule[]);
        return;
      case 'revoke':
        await this.deps.auth.signOut('device_revoked');
        return;
      case 'disconnect': {
        if (this.deps.onDisconnectCommand) {
          await this.deps.onDisconnectCommand(command.choice ?? 'stop_collection');
          return;
        }
        const state = (await this.deps.consent.get()).state;
        if (state === 'enabled' || state === 'paused') await this.deps.consent.apply({ type: 'stop' });
        await this.deps.auth.signOut('disconnect');
        return;
      }
    }
  }

  /** INV-6: tighten automatically, hold anything that would loosen for the user. */
  async mergeRemote(remote: readonly RemoteRule[]): Promise<void> {
    const inputs = await this.deps.gate.inputs();
    const levelNow = async (url: string) => decide(normalizeUrl(url), inputs).level;
    const levelWithout = async (url: string, ruleId: string) =>
      decide(normalizeUrl(url), { ...inputs, rules: inputs.rules.filter((r) => r.id !== ruleId) }).level;
    const plan = await planMerge(inputs.rules, remote, levelNow, levelWithout, this.deps.clock.now());
    await applyRemoteMerge(plan.apply, plan.remove, plan.pending);
  }
}
