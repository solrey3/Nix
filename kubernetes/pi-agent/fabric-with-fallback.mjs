#!/bin/node
// Text-only, bounded, buffered Fabric failover. Never logs inputs/provider errors.
import { spawn } from 'node:child_process';
import { pathToFileURL } from 'node:url';

export const primary = ['-V', 'Codex', '-m', 'gpt-6.1-sol'];
export const fallback = ['-V', 'ClaudeCode', '-m', 'claude-sonnet-5'];
const MAX_BYTES = 4 * 1024 * 1024;
const values = new Set(['-p', '--pattern', '-C', '--context', '--thinking', '--maxTokens',
  '-t', '--temperature', '-T', '--topp', '-P', '--presencepenalty', '-F', '--frequencypenalty', '-g', '--language']);
const switches = new Set(['-r', '--raw']);

export function validateArgs(args) {
  for (let i = 0; i < args.length; i++) {
    const flag = args[i].split('=')[0];
    if (switches.has(flag) && flag === args[i]) continue;
    if (!values.has(flag)) throw Error('Unsupported option: text helper accepts only pattern/context/model-tuning options; use native /bin/fabric explicitly for administration');
    if (!args[i].includes('=') && (++i >= args.length || args[i].startsWith('-'))) throw Error('Option requires a value');
    if (args[i].endsWith('=')) throw Error('Option requires a value');
  }
}

// Fabric lists an unavailable optional local Apple provider even on successful
// requests. Remove only this exact leading catalog diagnostic, not arbitrary text.
export function cleanOutput(text) {
  return text.replace(/^Apple Foundation Models Get "http:\/\/localhost:1976\/v1\/models": dial tcp (?:\[::1\]|127\.0\.0\.1):1976: connect: connection refused\r?\n/, '');
}

export async function runWithFallback(args, input, run, notice = () => {}) {
  validateArgs(args);
  let result = await run([...primary, ...args], input);
  if (result.cancelled || result.code === 130 || result.code === 137 || result.code === 143 || result.signal) return { ...result, text: '', provider: 'Codex' };
  if (result.code === 0 && cleanOutput(result.text).trim()) return { ...result, text: cleanOutput(result.text), provider: 'Codex' };
  notice('fabric: Codex request failed or returned no text; retrying once with ClaudeCode/claude-sonnet-5');
  result = await run([...fallback, ...args], input);
  if (result.code !== 0 || result.cancelled || result.signal || !cleanOutput(result.text).trim()) return { ...result, code: result.code || 1, text: '', provider: 'ClaudeCode' };
  return { ...result, text: cleanOutput(result.text), provider: 'ClaudeCode' };
}

export function createRunner({ timeoutMs = 120000 } = {}) {
  let child, cancelled = false;
  const env = { HOME: process.env.HOME || '/data/home', PATH: '/bin', TMPDIR: '/tmp', LANG: 'C.UTF-8' };
  for (const key of ['SSL_CERT_FILE', 'NODE_EXTRA_CA_CERTS']) if (process.env[key]) env[key] = process.env[key];
  function terminate(signal = 'SIGTERM') {
    if (!child?.pid) return;
    const target = child.pid;
    try { process.kill(-target, signal); } catch {}
    const timer = setTimeout(() => { try { process.kill(-target, 'SIGKILL'); } catch {} }, 2000);
    timer.unref();
  }
  const handlers = { SIGINT: () => { cancelled = true; terminate('SIGINT'); }, SIGTERM: () => { cancelled = true; terminate(); } };
  for (const [signal, handler] of Object.entries(handlers)) process.on(signal, handler);
  const run = (args, input) => new Promise(resolve => {
    if (cancelled) { resolve({ code: 143, text: '', cancelled }); return; }
    const childEnv = { ...env, PATH: args[1] === 'ClaudeCode' ? '/data/workspace/bin/fabric-claude-text:/bin' : env.PATH };
    const current = spawn('/bin/fabric', args, { env: childEnv, detached: true, stdio: ['pipe', 'pipe', 'pipe'] });
    child = current;
    let output = [], bytes = 0, overflow = false, timedOut = false, spawnError = false;
    const timer = setTimeout(() => { timedOut = true; terminate(); }, timeoutMs);
    child.stdout.on('data', chunk => { bytes += chunk.length; if (bytes > MAX_BYTES) { overflow = true; terminate(); } else output.push(chunk); });
    // Drain but do not retain provider diagnostics: they can contain sensitive input.
    child.stderr.on('data', () => {});
    child.stdin.on('error', () => {});
    child.once('error', () => { spawnError = true; });
    child.once('close', (code, signal) => {
      clearTimeout(timer); if (child === current) child = undefined;
      resolve({ code: overflow || spawnError ? 1 : timedOut ? 124 : code ?? (cancelled ? 143 : 1),
        signal: timedOut || overflow ? undefined : signal, cancelled,
        text: overflow || timedOut ? '' : Buffer.concat(output).toString('utf8') });
    });
    child.stdin.end(input);
  });
  return { run, close: () => { for (const [s, h] of Object.entries(handlers)) process.off(s, h); } };
}

async function main() {
  if (process.argv.includes('--help')) {
    console.log('Pipe text into /data/workspace/bin/fabric-with-fallback [--pattern NAME] [model-tuning options]. Buffered Codex/gpt-6.1-sol, then one ClaudeCode/claude-sonnet-5 retry on failure. No administrative, streaming, session or output-file options.');
    return;
  }
  const args = process.argv.slice(2);
  validateArgs(args);
  if (process.stdin.isTTY) throw Error('Pipe the input text to this helper');
  const chunks = []; let bytes = 0;
  for await (const chunk of process.stdin) { bytes += chunk.length; if (bytes > MAX_BYTES) throw Error('Input exceeds 4MiB'); chunks.push(chunk); }
  const runner = createRunner();
  try {
    const result = await runWithFallback(args, Buffer.concat(chunks), runner.run, message => console.error(message));
    if (result.code !== 0 || result.cancelled || result.signal) {
      console.error('fabric: request failed or cancelled; provider diagnostics suppressed');
      process.exitCode = result.cancelled ? 143 : result.code || 1;
    } else process.stdout.write(result.text);
  } finally { runner.close(); }
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch(() => { console.error('fabric: invalid request or helper failure; input/diagnostics suppressed. See --help.'); process.exitCode = 2; });
}
