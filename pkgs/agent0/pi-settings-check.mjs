// Runs inside the existing Bubblewrap boundary before the pinned CLI.
// Settings only: no auth, network, sessions, prompt, or SDK session creation.
import { readFileSync, lstatSync, existsSync } from 'node:fs';
import { SettingsManager } from '@piRoot@/dist/core/settings-manager.js';
try {
  if (process.env.HOME !== '/var/lib/agent0/pi-subscription' || process.cwd() !== '/var/lib/agent0/work') throw new Error();
  if (existsSync('/var/lib/agent0/work/.pi/settings.json')) throw new Error();
  const path = process.env.HOME + '/.pi/agent/settings.json';
  const st = lstatSync(path);
  if (!st.isFile() || st.uid !== process.getuid() || (st.mode & 0o777) !== 0o600) throw new Error();
  const raw = JSON.parse(readFileSync(path, 'utf8'));
  const settings = SettingsManager.inMemory(raw);
  const result = {
    sessionRetry: settings.getRetryEnabled(), providerMaxRetries: settings.getProviderRetrySettings().maxRetries,
    transport: settings.getTransport(), cacheWarming: settings.getCacheWarmingMode(), compaction: settings.getCompactionEnabled(),
  };
  const pinned = result.sessionRetry === false && result.providerMaxRetries === 0 && result.transport === 'sse' &&
    result.cacheWarming === 'off' && result.compaction === false;
  if (process.argv[2] === '--report') console.log(JSON.stringify({ effective: result, pinned }));
  if (!pinned) process.exitCode = 72;
} catch {
  console.error('Agent0 Pi settings check blocked'); process.exitCode = 72;
}
