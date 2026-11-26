/**
 * Contract compatibility (plan module M07; main plan "Compatibility negotiation").
 *
 * Checked at startup and every 6 hours. If the backend no longer supports this extension's
 * ext-contract version, the extension stops sending (queued authorized events are kept per
 * retention) and the popup says "Update required".
 */
import { EXT_CONTRACT_VERSION, validators, type Compat } from '../contract';
import { callApi, type ApiDeps } from '../api/http';
import type { Clock } from '../core/clock';
import { local, type CompatRecord } from '../storage';

export const COMPAT_PERIOD_MINUTES = 6 * 60;

export async function checkCompat(api: ApiDeps, clock: Clock, extVersion: string): Promise<CompatRecord> {
  const query = new URLSearchParams({ contract: EXT_CONTRACT_VERSION, ext_version: extVersion });
  const { data } = await callApi(api, {
    method: 'GET',
    path: `/ext/v1/compat?${query.toString()}`,
    validate: validators.validateCompat,
  });
  const compat = data as Compat;
  const record: CompatRecord = {
    supported: compat.supported,
    minContract: compat.min_contract,
    maxContract: compat.max_contract,
    checkedAt: clock.now(),
  };
  await local.set('compat', record);
  return record;
}

/** False only when the backend said this contract is unsupported. Unknown counts as supported. */
export async function sendingAllowed(): Promise<boolean> {
  return (await local.get('compat'))?.supported !== false;
}
