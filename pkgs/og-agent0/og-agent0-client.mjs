// Parent Agent0 adapter only. Not a model shell/tool and never a legacy fallback.
import net from 'node:net';
export function callOg(request, { socketPath = '/run/og-agent0/delegation-v1.sock' } = {}) {
  let wire;
  try { wire = Buffer.from(JSON.stringify(request) + '\n'); }
  catch { return Promise.reject(new Error('OG_INVALID_INPUT')); }
  if (wire.length > 16384) return Promise.reject(new Error('OG_FRAME_LIMIT'));
  return new Promise((resolve, reject) => {
    const socket = net.createConnection({ path: socketPath });
    const chunks = []; let bytes = 0; let settled = false;
    function fail(code) {
      if (settled) return;
      settled = true; socket.destroy(); reject(new Error(code));
    }
    socket.setTimeout(5000, () => fail('OG_TIMEOUT_OUTCOME_UNCERTAIN'));
    socket.on('connect', () => socket.end(wire)); // exactly one frame + SHUT_WR
    socket.on('error', () => fail('OG_TRANSPORT_OUTCOME_UNCERTAIN'));
    socket.on('data', chunk => {
      bytes += chunk.length;
      if (bytes > 8192) return fail('OG_RESPONSE_LIMIT');
      chunks.push(chunk);
    });
    socket.on('end', () => {
      if (settled) return;
      try {
        const data = Buffer.concat(chunks).toString('utf8');
        if (!data.endsWith('\n') || data.split('\n').length !== 2) return fail('OG_INVALID_RESPONSE');
        const response = JSON.parse(data);
        if (!response || typeof response !== 'object' || Array.isArray(response)) return fail('OG_INVALID_RESPONSE');
        settled = true; socket.destroy(); resolve(response);
      } catch { fail('OG_INVALID_RESPONSE'); }
    });
    // No automatic resubmission. Recover uncertainty using the original keys.
  });
}
