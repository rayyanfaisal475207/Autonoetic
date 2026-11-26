/**
 * The safe action of a failure (plan module M25), shared by the popup banner and the Status tab.
 *
 * Must be called directly from a click: "Grant access" asks Chrome for the permission inside the
 * user gesture, before anything is awaited.
 */
import { request } from '../messaging/client';
import type { FailureView } from '../messaging/protocol';
import { permissions, runtime, tabs } from '../platform/browser';

export const ACTION_LABELS: Record<FailureView['action'], string> = {
  retry: 'Retry now',
  sign_in: 'Sign in again',
  grant_permission: 'Grant access',
  update: 'Update',
  none: '',
};

export function runFailureAction(failure: FailureView): Promise<string> {
  switch (failure.action) {
    case 'grant_permission': {
      const asked = permissions.requestOrigins(failure.origins ?? []);
      return asked.then((granted) => (granted ? 'Access granted. Your choice applies again.' : 'Access was not granted; nothing changed.'));
    }
    case 'retry':
      // The worker retries and waits for the result before answering.
      return request('transport/retry', {}).then(({ retried }) =>
        retried > 0 ? `Retried ${retried === 1 ? 'one item' : `${retried} items`}.` : 'Retried.',
      );
    case 'sign_in':
      return request('auth/signIn', {}).then(() => 'Signed in.');
    case 'update':
      return tabs.open(`chrome://extensions/?id=${runtime.id()}`).then(() => 'Opened the extensions page: use Update there.');
    case 'none':
      return Promise.resolve('');
  }
}
