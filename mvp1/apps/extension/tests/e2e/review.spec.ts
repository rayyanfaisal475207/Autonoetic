/**
 * Memory and identity review against the mock (plan module M24): both tabs render the mock's
 * data, each action reaches the backend exactly once, "Not sure" merges nothing and is not asked
 * again, and when the backend does not serve the reviews the web app links are shown.
 */
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type ExtensionHandle, type MockBackend } from './support/fixtures';

async function openTab(extension: ExtensionHandle, name: 'Memory' | 'People') {
  const options = await extension.context.newPage();
  await options.goto(extension.url('options.html'));
  await options.getByRole('button', { name }).click();
  return options;
}

async function actionsSent(mock: MockBackend): Promise<{ path: string; body: { request_id: string; action?: string; decision?: string } }[]> {
  return (await mock.sent())
    .filter((r) => r.method === 'POST' && (/\/ext\/v1\/memory\/.+\/actions$/.test(r.path) || /\/ext\/v1\/identity-reviews\/.+/.test(r.path)))
    .map((r) => ({ path: r.path, body: r.body as { request_id: string } }));
}

test('the Memory tab shows evidence and confidence; Save reaches the backend once, even on a double click', async ({ extension, mock }) => {
  await extension.enableCollection();
  const options = await openTab(extension, 'Memory');
  const items = options.getByTestId('memory-item');
  await expect(items).toHaveCount(3);
  const asyncio = items.filter({ hasText: 'Read about asyncio' });
  await expect(asyncio).toContainText('Temporary');
  await expect(asyncio).toContainText('40%');
  await expect(asyncio).toContainText('Personal World Models');

  const axe = await new AxeBuilder({ page: options }).analyze();
  expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);

  await asyncio.getByRole('button', { name: 'Save' }).dblclick();
  await expect(options.getByRole('status')).toContainText('Saved “Read about asyncio”');
  await expect(asyncio).toContainText('Lasting, saved by you');
  const sent = await actionsSent(mock);
  expect(new Set(sent.map((s) => s.body.request_id)).size).toBe(1);
  expect(sent[0]?.body.action).toBe('save');
});

test('a memory can be corrected and deleted', async ({ extension, mock }) => {
  await extension.enableCollection();
  const options = await openTab(extension, 'Memory');
  const graphs = options.getByTestId('memory-item').filter({ hasText: 'Interested in knowledge graphs' });
  await graphs.getByRole('button', { name: 'Correct' }).click();
  await options.getByLabel('Corrected text').fill('Building a knowledge graph for my FYP');
  await options.getByRole('button', { name: 'Save correction' }).click();
  await expect(options.getByTestId('memory-item').filter({ hasText: 'Building a knowledge graph for my FYP' })).toContainText('Corrected by you');

  await options.getByTestId('memory-item').filter({ hasText: 'Researches retrieval-augmented generation' }).getByRole('button', { name: 'Delete' }).click();
  await expect(options.getByTestId('memory-item')).toHaveCount(2);
  expect((await actionsSent(mock)).map((s) => s.body.action)).toEqual(['correct', 'delete']);
});

test('"Not sure" merges nobody and is not asked again', async ({ extension, mock }) => {
  await extension.enableCollection();
  const options = await openTab(extension, 'People');
  const review = options.getByTestId('identity-review');
  await expect(review).toHaveCount(1);
  await expect(review).toContainText('Supervisor (from calendar)');
  await expect(review).toContainText('Friend (from browser)');
  await review.getByRole('button', { name: 'Not sure' }).click();
  await expect(options.getByRole('status')).toHaveText('Left as they are. You will not be asked about them again.');
  await expect(options.getByTestId('identity-empty')).toBeVisible();
  const decisions = Object.values((await mock.inspect()).identity_decisions as Record<string, string>);
  expect(decisions).toEqual(['not_sure']);

  await options.reload();
  await options.getByRole('button', { name: 'People' }).click();
  await expect(options.getByTestId('identity-empty')).toBeVisible();
  expect(await actionsSent(mock)).toHaveLength(1);
});

test('links to the web app when the backend does not serve the reviews', async ({ extension, mock }) => {
  await extension.enableCollection();
  await mock.queueFault('contract_unsupported', { endpoint: 'memory', times: 5 });
  await mock.queueFault('contract_unsupported', { endpoint: 'identity-reviews', times: 5 });
  const memory = await openTab(extension, 'Memory');
  const link = memory.getByTestId('review-fallback').getByRole('link');
  await expect(link).toHaveAttribute('href', 'http://localhost:3000/memory');
  const people = await openTab(extension, 'People');
  await expect(people.getByTestId('review-fallback').getByRole('link')).toHaveAttribute('href', 'http://localhost:3000/identity');
});
