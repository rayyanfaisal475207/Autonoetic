/**
 * Named alarms (plan module M05).
 *
 * MV3 service workers stop when idle, so periodic work uses `chrome.alarms` (minimum period 30 s),
 * never long timers. Modules register a named alarm with a handler; the registry creates the
 * alarm only if it is missing or its period changed (re-creating an alarm would restart its
 * countdown every time the worker wakes), and dispatches each firing to its handler.
 *
 * The `onAlarm` listener must be attached synchronously when the worker starts, so Chrome can
 * deliver an alarm that woke the worker: call `listen()` in the first turn of `main()`.
 */
import { alarms as platformAlarms, type Alarm } from './platform/browser';

export const ALARM_NAMES = ['flush', 'heartbeat', 'commands', 'config', 'compat', 'scoring-context', 'retention'] as const;
export type AlarmName = (typeof ALARM_NAMES)[number];

/** Chrome's minimum alarm period (MV3, Chrome 120+). */
export const MIN_PERIOD_MINUTES = 0.5;

export interface AlarmSpec {
  periodInMinutes: number;
  /** First firing; defaults to one period from now. */
  delayInMinutes?: number;
}

type Handler = (alarm: Alarm) => Promise<void> | void;

export class AlarmRegistry {
  private readonly specs = new Map<AlarmName, AlarmSpec>();
  private readonly handlers = new Map<AlarmName, Handler>();

  constructor(
    private readonly api = platformAlarms,
    private readonly onError: (name: string, error: unknown) => void = () => undefined,
  ) {}

  register(name: AlarmName, spec: AlarmSpec, handler: Handler): void {
    if (spec.periodInMinutes < MIN_PERIOD_MINUTES) {
      throw new Error(`alarm ${name}: Chrome's minimum period is ${MIN_PERIOD_MINUTES} minutes`);
    }
    if (this.specs.has(name)) throw new Error(`alarm ${name} is already registered`);
    this.specs.set(name, spec);
    this.handlers.set(name, handler);
  }

  /** Attach the onAlarm listener. Call synchronously at worker start. */
  listen(): () => void {
    return this.api.onAlarm((alarm) => {
      void this.dispatch(alarm);
    });
  }

  async dispatch(alarm: Alarm): Promise<void> {
    const handler = this.handlers.get(alarm.name as AlarmName);
    if (!handler) return;
    try {
      await handler(alarm);
    } catch (error) {
      this.onError(alarm.name, error);
    }
  }

  /** Create missing alarms and fix any whose period changed. Safe to call on every wake. */
  async ensureScheduled(): Promise<void> {
    for (const [name, spec] of this.specs) {
      const existing = await this.api.get(name);
      if (existing && existing.periodInMinutes === spec.periodInMinutes) continue;
      await this.api.create(name, {
        periodInMinutes: spec.periodInMinutes,
        delayInMinutes: spec.delayInMinutes ?? spec.periodInMinutes,
      });
    }
  }

  registered(): AlarmName[] {
    return [...this.specs.keys()];
  }
}
