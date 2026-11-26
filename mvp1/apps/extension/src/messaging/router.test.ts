import { describe, expect, it, vi } from 'vitest';
import { request, MessageError } from './client';
import { MESSAGE_KIND } from './protocol';
import { createRouter, RequestError, toMessageListener, type Handlers } from './router';

const ID = 'jbmbojfpioapmohcmcncpefdggpmknnf';
const ORIGIN = `chrome-extension://${ID}/`;
const options = { extensionId: ID, extensionOrigin: ORIGIN };
const popup = { id: ID, url: `${ORIGIN}popup.html` };

const status = { collection: 'off' as const, extensionVersion: '0.1.0', account: { signedIn: false }, updateRequired: false };
const handlers: Handlers = {
  ping: () => ({ pong: true }),
  'status/get': () => status,
};

const envelope = (type: string) => ({ kind: MESSAGE_KIND, type, payload: {} });

describe('router', () => {
  it('answers requests from extension pages', async () => {
    const route = createRouter(handlers, options);
    await expect(route(envelope('ping'), popup)).resolves.toEqual({ ok: true, result: { pong: true } });
  });

  it.each([
    ['another extension', { id: 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', url: 'chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/x.html' }],
    ['an injected script (page URL)', { id: ID, url: 'https://bank.example/account' }],
    ['a sender without a URL', { id: ID }],
    ['a look-alike origin', { id: ID, url: `chrome-extension://${ID}.evil/popup.html` }],
  ])('refuses %s', async (_name, sender) => {
    const route = createRouter(handlers, options);
    const response = await route(envelope('status/get'), sender);
    expect(response).toEqual({ ok: false, error: { code: 'forbidden_sender', message: expect.any(String) } });
  });

  it('ignores messages that are not protocol requests', () => {
    const route = createRouter(handlers, options);
    expect(route({ hello: 'world' }, popup)).toBeUndefined();
    expect(route(null, popup)).toBeUndefined();
    expect(route({ kind: MESSAGE_KIND, type: 'ping' }, popup)).toBeUndefined();
  });

  it('reports unknown requests, including prototype names', async () => {
    const route = createRouter(handlers, options);
    expect((await route(envelope('nope'), popup))?.ok).toBe(false);
    const proto = await route(envelope('toString'), popup);
    expect(proto).toEqual({ ok: false, error: { code: 'unknown_request', message: expect.any(String) } });
  });

  it('hides internal error detail but keeps RequestError codes', async () => {
    const onError = vi.fn();
    const route = createRouter(
      {
        ping: () => {
          throw new Error('database password is hunter2');
        },
        'status/get': () => {
          throw new RequestError('bad_request', 'collection is not set up');
        },
      },
      { ...options, onError },
    );
    expect(await route(envelope('ping'), popup)).toEqual({
      ok: false,
      error: { code: 'internal_error', message: 'the request failed' },
    });
    expect(await route(envelope('status/get'), popup)).toEqual({
      ok: false,
      error: { code: 'bad_request', message: 'collection is not set up' },
    });
    expect(onError).toHaveBeenCalledTimes(2);
  });

  it('works as a runtime.onMessage listener', async () => {
    const listener = toMessageListener(createRouter(handlers, options));
    const sendResponse = vi.fn();
    expect(listener(envelope('ping'), popup, sendResponse)).toBe(true);
    await vi.waitFor(() => expect(sendResponse).toHaveBeenCalledWith({ ok: true, result: { pong: true } }));
    expect(listener('not a request', popup, sendResponse)).toBe(false);
  });
});

describe('client', () => {
  it('round-trips through the router', async () => {
    const route = createRouter(handlers, options);
    const transport = (message: unknown) => route(message, popup) ?? Promise.resolve(undefined);
    await expect(request('status/get', {}, transport)).resolves.toEqual(status);
  });

  it('turns error envelopes and missing answers into MessageError', async () => {
    const route = createRouter(handlers, options);
    const stranger = (message: unknown) => route(message, { id: 'x' }) ?? Promise.resolve(undefined);
    await expect(request('ping', {}, stranger)).rejects.toMatchObject({ code: 'forbidden_sender' });
    await expect(request('ping', {}, async () => undefined)).rejects.toBeInstanceOf(MessageError);
  });
});
