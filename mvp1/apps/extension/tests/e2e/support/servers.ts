/**
 * Starts (or reuses) the mock /ext/v1 backend and the test site for the E2E suite.
 */
import { spawn, type ChildProcess } from 'node:child_process';
import { existsSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
// The test site is plain JavaScript shared with manual testing.
import { startTestSite } from '../../../../../tools/ext-test-site/server.mjs';

export const MOCK_PORT = 8790; // the local build's default API origin
export const SITE_PORT = 8791;
export const MOCK_ORIGIN = `http://127.0.0.1:${MOCK_PORT}`;

const MVP1 = resolve(fileURLToPath(new URL('../../../../..', import.meta.url)));

async function responds(url: string): Promise<boolean> {
  try {
    const response = await fetch(url, { signal: AbortSignal.timeout(1000) });
    return response.ok;
  } catch {
    return false;
  }
}

export interface RunningServer {
  stop(): Promise<void>;
}

/** Start the mock, or reuse one a developer already runs on the same port. */
export async function startMockBackend(): Promise<RunningServer> {
  const compat = `${MOCK_ORIGIN}/ext/v1/compat?contract=1.0.0`;
  if (await responds(compat)) {
    return { stop: async () => undefined };
  }
  const python = join(
    MVP1,
    '.venv',
    process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python',
  );
  if (!existsSync(python)) {
    throw new Error(`mock backend needs the mvp1 workspace: run "uv sync --all-packages" in ${MVP1}`);
  }
  const child: ChildProcess = spawn(python, ['-m', 'mock_ext_backend', '--port', String(MOCK_PORT)], {
    cwd: MVP1,
    stdio: ['ignore', 'ignore', 'pipe'],
  });
  let stderr = '';
  child.stderr?.on('data', (chunk: Buffer) => {
    stderr = (stderr + chunk.toString()).slice(-4000);
  });
  for (let attempt = 0; attempt < 100; attempt += 1) {
    if (await responds(compat)) {
      return {
        stop: async () => {
          child.kill();
          await new Promise((done) => setTimeout(done, 100));
        },
      };
    }
    if (child.exitCode !== null) break;
    await new Promise((done) => setTimeout(done, 200));
  }
  child.kill();
  throw new Error(`mock backend did not start on ${MOCK_ORIGIN}:\n${stderr}`);
}

export async function startSite(): Promise<RunningServer> {
  const site = await startTestSite({ port: SITE_PORT });
  return { stop: () => site.close() };
}
