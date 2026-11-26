/**
 * PKCE (RFC 7636, S256) and the OAuth `state` value for sign-in (plan module M07).
 */

function base64Url(bytes: Uint8Array): string {
  let binary = '';
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function randomToken(byteLength: number): string {
  return base64Url(crypto.getRandomValues(new Uint8Array(byteLength)));
}

/** 32 random bytes -> 43 base64url characters, the RFC 7636 minimum length and alphabet. */
export function createVerifier(): string {
  return randomToken(32);
}

export async function challengeFor(verifier: string): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier));
  return base64Url(new Uint8Array(digest));
}

/** Unguessable value tying the redirect back to this sign-in attempt. */
export function createState(): string {
  return randomToken(24);
}
