#!/usr/bin/env node
import { spawn } from 'node:child_process';
import { readFile, writeFile, rename, mkdir, chmod, access } from 'node:fs/promises';
import { homedir } from 'node:os';
import { join, dirname } from 'node:path';
import { StringDecoder } from 'node:string_decoder';

const configPath = process.env.PI_TELEGRAM_CONFIG || join(homedir(), '.config/pi-telegram/config.json');
const config = JSON.parse(await readFile(configPath, 'utf8'));
if (!/^\d+$/.test(String(config.userId)) || !/^\d+:[\w-]+$/.test(config.token)) {
  throw new Error('Set numeric userId and bot token in ' + configPath);
}
const owner = String(config.userId);
const base = dirname(configPath);
const statePath = join(base, 'state.json');
const sessionsDir = join(base, 'sessions');
await mkdir(sessionsDir, { recursive: true, mode: 0o700 });
let state;
try { state = JSON.parse(await readFile(statePath, 'utf8')); }
catch (e) { if (e.code !== 'ENOENT') throw e; state = { offset: 0, sessionFile: null }; }
// Pi persists sessions lazily; an unused fresh session may have no file yet.
if (state.sessionFile) {
  try { await access(state.sessionFile); }
  catch (e) { if (e.code !== 'ENOENT') throw e; state.sessionFile = null; }
}
async function save() {
  const tmp = statePath + '.tmp';
  await writeFile(tmp, JSON.stringify(state), { mode: 0o600 });
  await chmod(tmp, 0o600);
  await rename(tmp, statePath);
}
const api = async (method, params = {}, timeout = 45000) => {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    const response = await fetch(`https://api.telegram.org/bot${config.token}/${method}`, {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify(params), signal: controller.signal,
    });
    const data = await response.json();
    if (!data.ok) {
      const err = new Error(`Telegram ${method}: ${data.error_code} ${data.description}`);
      err.status = data.error_code;
      throw err;
    }
    return data.result;
  } finally { clearTimeout(timer); }
};
// Telegram limits messages to 4096 UTF-16 code units. Split at safe code point boundaries.
function chunks(text) {
  const chars = Array.from(text || '(No text response)');
  const result = [];
  while (chars.length) {
    let length = 0, count = 0;
    while (count < chars.length && length + chars[count].length <= 3900) length += chars[count++].length;
    result.push(chars.splice(0, count).join(''));
  }
  return result;
}
const send = async (text) => {
  for (const part of chunks(text)) await api('sendMessage', { chat_id: owner, text: part });
};

// Keep one plain-text Telegram message visibly updating while Pi is thinking.
async function workingMessage() {
  const posted = await api('sendMessage', { chat_id: owner, text: 'Working on it…' });
  let preview = '', tool = '', last = 'Working on it…';
  let pending = Promise.resolve();
  const edit = text => api('editMessageText', { chat_id: owner, message_id: posted.message_id, text });
  const timer = setInterval(() => {
    const body = Array.from(preview).slice(-3500).join('');
    const next = `Working…${tool ? ` (${tool})` : ''}${body ? `\n\n${body}` : ''}`;
    if (next === last) return;
    last = next;
    pending = pending.then(() => edit(next)).catch(err => console.error('Progress edit failed'));
  }, 2500);
  return {
    update(text, currentTool) { preview = text; tool = currentTool; },
    async finish(text) {
      clearInterval(timer);
      await pending;
      const [first, ...rest] = chunks(text);
      try { await edit(first); }
      catch (err) { console.error('Final edit failed'); await send(text); return; }
      for (const part of rest) await api('sendMessage', { chat_id: owner, text: part });
    },
    async fail(error) {
      clearInterval(timer);
      await pending;
      try { await edit(`Request failed: ${error}`); }
      catch { await send(`Request failed: ${error}`); }
    },
  };
}

class PiRpc {
  constructor() {
    const args = ['--mode', 'rpc', '--session-dir', sessionsDir];
    if (state.sessionFile) args.push('--session', state.sessionFile);
    if (config.model) args.push('--model', config.model);
    this.proc = spawn(config.piBinary || 'pi', args, { cwd: config.cwd || homedir(), stdio: ['pipe', 'pipe', 'inherit'] });
    this.pending = new Map();
    this.id = 0;
    this.listeners = new Set();
    this.dead = false;
    this.proc.on('error', (err) => this.fail(err));
    this.proc.on('exit', (code) => this.fail(new Error(`pi exited (${code})`)));
    const decoder = new StringDecoder('utf8');
    let buffer = '';
    this.proc.stdout.on('data', chunk => {
      buffer += decoder.write(chunk);
      let i;
      while ((i = buffer.indexOf('\n')) !== -1) {
        const line = buffer.slice(0, i).replace(/\r$/, '');
        buffer = buffer.slice(i + 1);
        try { this.receive(JSON.parse(line)); } catch (e) { console.error('Invalid pi RPC event:', e); }
      }
    });
  }
  fail(err) {
    if (this.dead) return;
    this.dead = true;
    for (const { reject } of this.pending.values()) reject(err);
    this.pending.clear();
    for (const listener of this.listeners) listener({ type: 'rpc_dead', error: err });
  }
  receive(event) {
    if (event.type === 'response' && this.pending.has(event.id)) {
      const { resolve, reject } = this.pending.get(event.id);
      this.pending.delete(event.id);
      event.success ? resolve(event.data) : reject(new Error(event.error || `${event.command} failed`));
    }
    if (event.type === 'extension_ui_request' && ['select', 'confirm', 'input', 'editor'].includes(event.method)) {
      this.proc.stdin.write(JSON.stringify({ type: 'extension_ui_response', id: event.id, cancelled: true }) + '\n');
    }
    for (const listener of this.listeners) listener(event);
  }
  async command(type, fields = {}) {
    if (type === 'prompt' && this.modelTransition) await this.modelTransition;
    if (this.dead) return Promise.reject(new Error('pi is not running'));
    const id = String(++this.id);
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.proc.stdin.write(JSON.stringify({ id, type, ...fields }) + '\n', err => {
        if (err && this.pending.has(id)) { this.pending.delete(id); reject(err); }
      });
    });
  }
  async prompt(message, images, onProgress = () => {}) {
    let text = '', partial = '', tool = '', error = null;
    let finish;
    const settled = new Promise((resolve, reject) => { finish = { resolve, reject }; });
    const listener = event => {
      if (event.type === 'message_start' && event.message?.role === 'assistant') partial = '';
      if (event.type === 'message_update' && event.assistantMessageEvent?.type === 'text_delta') {
        partial += event.assistantMessageEvent.delta;
        onProgress(text + partial, tool);
      }
      if (event.type === 'tool_execution_start') {
        tool = `using ${event.toolName}`;
        onProgress(text + partial, tool);
      }
      if (event.type === 'tool_execution_end') {
        tool = '';
        onProgress(text + partial, tool);
      }
      if (event.type === 'message_end' && event.message?.role === 'assistant') {
        text += (event.message.content || []).filter(c => c.type === 'text').map(c => c.text).join('') + '\n';
        partial = '';
        onProgress(text, tool);
        if (event.message.stopReason === 'error') error = event.message.errorMessage || 'Model error';
      }
      if (event.type === 'agent_settled') finish.resolve();
      if (event.type === 'rpc_dead') finish.reject(event.error);
    };
    this.listeners.add(listener);
    try {
      await this.command('prompt', { message, ...(images.length ? { images } : {}) });
      await settled;
      return error ? `${text}\nError: ${error}`.trim() : text.trim();
    } finally { this.listeners.delete(listener); }
  }
}
const pi = new PiRpc();
// OpenRouter automatic quota fallback disabled by owner request.
async function rememberSession() {
  const info = await pi.command('get_state');
  state.sessionFile = info.sessionFile || null;
  await save();
  return info;
}
await rememberSession();
// Use the configured existing Pi model; no fallback.


async function imageFrom(message) {
  const item = message.photo?.at(-1) || (message.document?.mime_type?.startsWith('image/') ? message.document : null);
  if (!item) return null;
  if (item.file_size > 20 * 1024 * 1024) throw new Error('Image exceeds Telegram’s 20 MB bot download limit. Send a smaller image.');
  const file = await api('getFile', { file_id: item.file_id });
  if (!file.file_path || file.file_size > 20 * 1024 * 1024) throw new Error('Image unavailable or too large.');
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 45000);
  try {
    const response = await fetch(`https://api.telegram.org/file/bot${config.token}/${file.file_path}`, { signal: controller.signal });
    if (!response.ok) throw new Error(`Image download failed (${response.status})`);
    const bytes = Buffer.from(await response.arrayBuffer());
    if (bytes.length > 20 * 1024 * 1024) throw new Error('Image too large.');
    let mimeType;
    if (bytes.subarray(0, 3).equals(Buffer.from([0xff, 0xd8, 0xff]))) mimeType = 'image/jpeg';
    else if (bytes.subarray(0, 8).equals(Buffer.from([137,80,78,71,13,10,26,10]))) mimeType = 'image/png';
    else if (bytes.toString('ascii', 0, 4) === 'RIFF' && bytes.toString('ascii', 8, 12) === 'WEBP') mimeType = 'image/webp';
    else if (bytes.toString('ascii', 0, 3) === 'GIF') mimeType = 'image/gif';
    else throw new Error('Unsupported image (send JPEG, PNG, WebP or GIF).');
    return { type: 'image', mimeType, data: bytes.toString('base64') };
  } finally { clearTimeout(timer); }
}
async function handleTelegram(update) {
  const message = update.message;
  // Only the owner's private chat; never reply to unauthorized users/groups.
  if (!message || String(message.from?.id) !== owner || message.chat?.type !== 'private' || String(message.chat.id) !== owner) return;
  if (message.date && message.date < config.activatedAt) return;
  const text = (message.text || message.caption || '').trim();
  const cmd = text.match(/^\/(\w+)(?:@\w+)?(?:\s|$)/)?.[1]?.toLowerCase();
  if (cmd === 'start' || cmd === 'help') { await send('Send text or an image with a caption to Pi. /new starts a fresh saved session. /status shows the active session.'); return; }
  if (cmd === 'new') {
    const result = await pi.command('new_session');
    if (result?.cancelled) { await send('New session cancelled by Pi.'); return; }
    await rememberSession();
    await send('New Pi session started.');
    return;
  }
  if (cmd === 'status') {
    const info = await pi.command('get_state');
    await send(`Session: ${info.sessionId}\nModel: ${info.model ? `${info.model.provider}/${info.model.id}` : 'none'}\nWorking directory: ${config.cwd || homedir()}`);
    return;
  }
  const image = await imageFrom(message);
  if (!text && !image) { await send('Send text, a photo, or an image document (optionally with a caption).'); return; }
  // Never forward Telegram bot commands to Pi's command/template interpreter.
  if (text.startsWith('/') && cmd) { await send('Unknown command. Send /help for commands.'); return; }
  const progress = await workingMessage();
  try {
    const response = await pi.prompt(text || 'Describe this image.', image ? [image] : [], progress.update);
    await rememberSession();
    await progress.finish(response || '(Pi returned no text.)');
  } catch (err) {
    await progress.fail('AI request failed; no automatic retry.');
    // Do not send a second failure message from the polling loop.
    if (pi.dead) throw err;
  }
}


let stopping = false;
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => {
  stopping = true;
  pi.proc.kill(signal);
});
console.log('Telegram bridge running (private owner-only chat).');
while (!stopping) {
  try {
    const updates = await api('getUpdates', { offset: state.offset, timeout: 25, allowed_updates: ['message'] }, 35000);
    for (const update of updates) {
      state.offset = update.update_id + 1;
      await save();
      try { await handleTelegram(update); }
      catch (err) {
        console.error('Update failed');
        if (String(update.message?.from?.id) === owner && update.message?.chat?.type === 'private') {
          try { await send('Request failed; no automatic retry.'); } catch (sendError) { console.error(sendError); }
        }
        if (pi.dead) throw err;
      }
      state.offset = update.update_id + 1;
      await save();
    }
  } catch (err) {
    console.error('Polling failed; status:', err.status || 'unavailable');
    if (pi.dead || err.status === 401 || err.status === 409) process.exit(1);
    await new Promise(resolve => setTimeout(resolve, 5000));
  }
}
