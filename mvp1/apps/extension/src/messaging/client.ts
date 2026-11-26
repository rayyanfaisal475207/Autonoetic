/**
 * UI side of the message protocol: `request('status/get', {})` from the popup or options page.
 */
import { messages } from '../platform/browser';
import {
  MESSAGE_KIND,
  type ErrorCode,
  type RequestEnvelope,
  type RequestOf,
  type RequestType,
  type ResponseEnvelope,
  type ResponseOf,
} from './protocol';

export class MessageError extends Error {
  constructor(
    readonly code: ErrorCode | 'no_response',
    message: string,
  ) {
    super(message);
    this.name = 'MessageError';
  }
}

export type Transport = (message: unknown) => Promise<unknown>;

export async function request<T extends RequestType>(
  type: T,
  payload: RequestOf<T>,
  send: Transport = messages.send,
): Promise<ResponseOf<T>> {
  const envelope: RequestEnvelope<T> = { kind: MESSAGE_KIND, type, payload };
  const response = (await send(envelope)) as ResponseEnvelope<ResponseOf<T>> | undefined;
  if (!response || typeof response !== 'object' || !('ok' in response)) {
    throw new MessageError('no_response', `no response to "${type}"`);
  }
  if (!response.ok) {
    throw new MessageError(response.error.code, response.error.message);
  }
  return response.result;
}
