import { describe, expect, it } from 'vitest';
import { ApiProblem, type ApiRequest } from '../api/http';
import { FakeClock, MINUTE } from '../core/clock';
import { ReviewClient } from './remote';

const MEMORY = {
  memory_id: '00000000-0000-4000-8000-000000000011',
  tier: 'temporary',
  label: 'Read about asyncio',
  confidence: 0.4,
  correction_state: 'none',
  saved: false,
  evidence: [{ url_id: `sha256:${'a'.repeat(64)}`, title: 'Personal World Models', observed_at: '2026-11-28T10:00:00Z' }],
  updated_at: '2026-11-30T10:00:00Z',
};

function client(respond: (request: Omit<ApiRequest<unknown>, 'accessToken'>) => unknown, signedIn = true) {
  const calls: Omit<ApiRequest<unknown>, 'accessToken'>[] = [];
  const clock = new FakeClock('2026-12-01T10:00:00Z');
  let n = 0;
  const reviews = new ReviewClient({
    clock,
    webAppOrigin: 'https://app.example',
    newId: () => `0190a000-0000-7000-8000-${String((n += 1)).padStart(12, '0')}`,
    auth: {
      status: async () => ({ signedIn }) as never,
      authorized: async <T,>(request: Omit<ApiRequest<T>, 'accessToken'>) => {
        calls.push(request as never);
        const data = respond(request as never);
        if (data instanceof Error) throw data;
        return { status: data === undefined ? 204 : 200, data: data as T, headers: new Headers() };
      },
    },
  });
  return { reviews, calls, clock };
}

describe('memory and identity review (M24)', () => {
  it('lists memories by tier', async () => {
    const { reviews, calls } = client(() => ({ items: [MEMORY] }));
    expect(await reviews.memory('temporary')).toEqual({ available: true, items: [MEMORY] });
    expect(calls[0]?.path).toBe('/ext/v1/memory?tier=temporary');
  });

  it('a repeated action on the same item reuses its request_id, so it applies once', async () => {
    const { reviews, calls, clock } = client(() => undefined);
    await reviews.memoryAction(MEMORY.memory_id, 'save');
    await reviews.memoryAction(MEMORY.memory_id, 'save');
    const ids = calls.map((c) => (c.body as { request_id: string }).request_id);
    expect(ids[0]).toBe(ids[1]);
    clock.advance(2 * MINUTE);
    await reviews.memoryAction(MEMORY.memory_id, 'save');
    expect((calls[2]?.body as { request_id: string }).request_id).not.toBe(ids[0]);
    expect(calls[0]).toMatchObject({ method: 'POST', path: `/ext/v1/memory/${MEMORY.memory_id}/actions`, body: { action: 'save' } });
  });

  it('a correction needs a label, which is sent', async () => {
    const { reviews, calls } = client(() => undefined);
    await expect(reviews.memoryAction(MEMORY.memory_id, 'correct', '  ')).rejects.toThrow(RangeError);
    await reviews.memoryAction(MEMORY.memory_id, 'correct', ' Learning asyncio ');
    expect(calls[0]?.body).toMatchObject({ action: 'correct', corrected_label: 'Learning asyncio' });
  });

  it('one decision per review: any repeat is the same request', async () => {
    const { reviews, calls } = client(() => undefined);
    const id = '00000000-0000-4000-8000-000000000021';
    await reviews.identityDecision(id, 'not_sure');
    await reviews.identityDecision(id, 'same');
    const bodies = calls.map((c) => c.body as { request_id: string; decision: string });
    expect(bodies[0]?.request_id).toBe(bodies[1]?.request_id);
    expect(calls[0]?.path).toBe(`/ext/v1/identity-reviews/${id}`);
  });

  it('falls back to the web app when the backend does not serve the reviews, or the user is signed out', async () => {
    const notFound = client(() => new ApiProblem(404, 'not_found', false));
    expect(await notFound.reviews.memory()).toEqual({ available: false, reason: 'not_supported', fallbackUrl: 'https://app.example/memory' });
    const old = client(() => new ApiProblem(409, 'contract_unsupported', false));
    expect(await old.reviews.identityReviews()).toEqual({ available: false, reason: 'not_supported', fallbackUrl: 'https://app.example/identity' });
    const down = client(() => new ApiProblem(503, 'service_unavailable', true));
    expect(await down.reviews.memory()).toMatchObject({ available: false, reason: 'offline' });
    const out = client(() => ({ items: [] }), false);
    expect(await out.reviews.memory()).toMatchObject({ available: false, reason: 'signed_out' });
    expect(out.calls).toEqual([]);
  });

  it('a failed action that may be retried keeps its request_id for the retry', async () => {
    let fail = true;
    const { reviews, calls } = client(() => (fail ? new ApiProblem(503, 'service_unavailable', true) : undefined));
    await expect(reviews.memoryAction(MEMORY.memory_id, 'delete')).rejects.toThrow(ApiProblem);
    fail = false;
    await reviews.memoryAction(MEMORY.memory_id, 'delete');
    expect((calls[0]?.body as { request_id: string }).request_id).toBe((calls[1]?.body as { request_id: string }).request_id);
  });
});
