import assert from 'node:assert/strict';
import { test } from 'node:test';
import net from 'node:net';
import { mkdtemp, rm } from 'node:fs/promises';
import { callOg } from './og-agent0-client.mjs';
const root = new URL('.', import.meta.url).pathname;
async function fixture(t, response) {
  const dir = await mkdtemp(root + 'fx-node-');
  let calls = 0;
  const server = net.createServer({ allowHalfOpen: true }, socket => {
    calls++; let input = '';
    socket.on('data', data => { input += data; });
    socket.on('end', () => {
      assert.equal(input.split('\n').length, 2);
      socket.end(response);
    });
  });
  const path = dir + '/s';
  await new Promise(resolve => server.listen(path, resolve));
  t.after(async () => {
    await new Promise(resolve => server.close(resolve));
    await rm(dir, { recursive: true }); // disposable test fixture only
  });
  return { path, count: () => calls };
}
test('parent adapter uses one frame/half-close and no retry', async t => {
  const f = await fixture(t, '{"ok":true,"state":"queued"}\n');
  assert.deepEqual(await callOg({ op: 'status', receiptId: 'a'.repeat(32) }, { socketPath: f.path }), { ok: true, state: 'queued' });
  assert.equal(f.count(), 1);
});
test('oversized input never connects', async t => {
  const f = await fixture(t, '{}\n');
  await assert.rejects(callOg({ intent: 'x'.repeat(17000) }, { socketPath: f.path }), { message: 'OG_FRAME_LIMIT' });
  assert.equal(f.count(), 0);
});
test('invalid and oversized replies produce fixed nonsecret errors', async t => {
  const f = await fixture(t, 'private-fixture-not-json\n');
  await assert.rejects(callOg({ op: 'status' }, { socketPath: f.path }), { message: 'OG_INVALID_RESPONSE' });
  const big = await fixture(t, 'x'.repeat(9000));
  await assert.rejects(callOg({ op: 'status' }, { socketPath: big.path }), { message: 'OG_RESPONSE_LIMIT' });
});
