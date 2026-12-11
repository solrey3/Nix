import { test } from 'node:test';
import assert from 'node:assert/strict';
import { runWithFallback, validateArgs, cleanOutput } from './fabric-with-fallback.mjs';

const input = Buffer.from('private test prompt\n');
function runner(results) {
  const calls = [];
  return { calls, run: async (args, bytes) => { calls.push({ args, bytes }); return results[calls.length - 1]; } };
}
test('primary success never calls fallback', async () => {
  const r = runner([{ code: 0, text: 'OK\n' }]);
  const result = await runWithFallback(['--thinking', 'low'], input, r.run);
  assert.equal(result.provider, 'Codex'); assert.equal(r.calls.length, 1);
  assert.deepEqual(r.calls[0].args, ['-V', 'Codex', '-m', 'gpt-6.1-sol', '--thinking', 'low']);
});
test('failed partial output is discarded, original input retried exactly once', async () => {
  const r = runner([{ code: 1, text: 'partial private output' }, { code: 0, text: 'fallback answer' }]);
  const notices = [];
  const result = await runWithFallback(['-p', 'summarize'], input, r.run, x => notices.push(x));
  assert.equal(result.text, 'fallback answer'); assert.equal(result.provider, 'ClaudeCode');
  assert.equal(r.calls.length, 2); assert.equal(notices.length, 1);
  assert.deepEqual(r.calls[1].args, ['-V', 'ClaudeCode', '-m', 'claude-sonnet-5', '-p', 'summarize']);
  assert.equal(r.calls[0].bytes, input); assert.equal(r.calls[1].bytes, input);
  assert.ok(!notices[0].includes('private'));
});
test('empty successful response triggers fallback', async () => {
  const r = runner([{ code: 0, text: '\n' }, { code: 0, text: 'OK' }]);
  assert.equal((await runWithFallback([], input, r.run)).provider, 'ClaudeCode');
});
test('known nonfatal catalog warning does not cause fallback', async () => {
  const warning = 'Apple Foundation Models Get "http://localhost:1976/v1/models": dial tcp [::1]:1976: connect: connection refused\n';
  const r = runner([{ code: 0, text: warning + 'OK\n' }]);
  assert.equal((await runWithFallback([], input, r.run)).text, 'OK\n');
  assert.equal(r.calls.length, 1); assert.equal(cleanOutput('ordinary model output'), 'ordinary model output');
});
test('cancellation, OOM and termination never trigger fallback', async () => {
  for (const status of [{ code: 130 }, { code: 137 }, { code: 143 }, { code: 1, signal: 'SIGTERM' }, { code: 1, cancelled: true }]) {
    const r = runner([{ ...status, text: 'partial' }]);
    assert.equal((await runWithFallback([], input, r.run)).text, ''); assert.equal(r.calls.length, 1);
  }
});
test('bounded attempt timeout can trigger fallback', async () => {
  const r = runner([{ code: 124, text: '' }, { code: 0, text: 'OK' }]);
  assert.equal((await runWithFallback([], input, r.run)).provider, 'ClaudeCode');
});
test('both failures never expose either partial response', async () => {
  const r = runner([{ code: 1, text: 'private primary' }, { code: 2, text: 'private fallback' }]);
  const result = await runWithFallback([], input, r.run);
  assert.equal(result.code, 2); assert.equal(result.text, ''); assert.equal(r.calls.length, 2);
});
test('reject administrative, mutating and model override flags', () => {
  for (const args of [['--setup'], ['--updatepatterns'], ['-o', '/tmp/out'], ['--session', 'x'], ['-m', 'paid-model'], ['--vendor=Other'], ['--stream'], ['--pattern'], ['--thinking=']]) assert.throws(() => validateArgs(args));
  assert.doesNotThrow(() => validateArgs(['--pattern=summarize', '--thinking', 'low', '--maxTokens', '1024', '--raw']));
});
