/**
 * Event identity (plan module M18; decision D-M18).
 *
 * `event_id` is a UUIDv7 (RFC 9562) minted once, when an occurrence is committed locally, and
 * reused on every checkpoint and retry, so the backend can deduplicate whatever the network does.
 * Pure: the time and the 10 random bytes come in as arguments.
 *
 * Layout: 48-bit Unix time in ms | version 7 | 12 random bits | variant 10 | 62 random bits.
 */

export const UUID_V7 = /^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

export function uuidv7(at: number, random: Uint8Array): string {
  if (!Number.isInteger(at) || at < 0 || at > 0xffff_ffff_ffff) throw new RangeError('uuidv7 needs a 48-bit millisecond time');
  if (random.length < 10) throw new RangeError('uuidv7 needs 10 random bytes');
  const bytes = new Uint8Array(16);
  let time = at;
  for (let i = 5; i >= 0; i -= 1) {
    bytes[i] = time % 256;
    time = Math.floor(time / 256);
  }
  bytes.set(random.subarray(0, 10), 6);
  bytes[6] = 0x70 | (bytes[6]! & 0x0f);
  bytes[8] = 0x80 | (bytes[8]! & 0x3f);
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

/** The millisecond time encoded in a UUIDv7. */
export function uuidv7Time(id: string): number {
  return Number.parseInt(id.replace(/-/g, '').slice(0, 12), 16);
}
