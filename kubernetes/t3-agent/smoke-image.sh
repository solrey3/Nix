#!/usr/bin/env bash
# Run inside a disposable network-isolated container, never on the host.
set -euo pipefail
[[ $(id -u):$(id -g) == 1000:1000 && $(id -un) == agent && $HOME == /home/agent ]]
awk '$1 == 0 && $2 != 0 {mapped=1} END {exit !mapped}' /proc/self/uid_map
grep -q '^Seccomp:[[:space:]]*2$' /proc/self/status
[[ $(sudo -n id -u) == 0 && $(unshare -Ur id -u) == 0 ]]
if unshare -Urn true 2>/dev/null; then
  echo 'Unexpected network namespace permission' >&2
  exit 1
fi
[[ -w $HOME && $(npm prefix -g) == "$HOME/.local" ]]
for tool in git gh gcc cargo go python3 uv npm pnpm fd rg Xvfb openbox x11vnc xdotool import; do
  command -v "$tool" >/dev/null
done
for tool in t3 claude codex pi hermes; do
  if command -v "$tool" >/dev/null; then
    echo "Unexpected runtime CLI in image: $tool" >&2
    exit 1
  fi
done
node --version
pnpm --version
uv --version
playwright --version
google-chrome-stable --version

# No published sockets, saved logins, agent credentials or external test pages.
xvfb-run -n 99 -s '-screen 0 1440x900x24 -nolisten tcp' dbus-run-session -- bash -se <<'SCREEN'
set -euo pipefail
work=$(mktemp -d)
openbox --sm-disable >"$work/openbox.log" 2>&1 &
wm=$!
openssl rand -base64 6 > "$work/vnc"
x11vnc -display :99 -rfbport 5999 -localhost -passwdfile "$work/vnc" -forever >"$work/vnc.log" 2>&1 &
vnc=$!
trap 'kill "$vnc" "$wm" 2>/dev/null || :; rm -rf "$work"' EXIT
for _ in {1..50}; do
  if grep -q '^PORT=5999' "$work/vnc.log" && xprop -root _NET_SUPPORTING_WM_CHECK | grep -q 'window id'; then
    break
  fi
  sleep 0.1
done
kill -0 "$vnc" "$wm"
xprop -root _NET_SUPPORTING_WM_CHECK | grep -q 'window id'
[[ $(xdotool getdisplaygeometry) == '1440 900' ]]
import -window root "$work/screen.png"
test -s "$work/screen.png"
python3 - <<'PY'
import socket
with socket.create_connection(('127.0.0.1', 5999), timeout=3) as client:
    assert client.recv(12).startswith(b'RFB ')
PY
node <<'JS'
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
(async () => {
  for (const headless of [true, false]) {
    const browser = await chromium.launch({ channel: 'chrome', headless, chromiumSandbox: true });
    try {
      const page = await browser.newPage();
      await page.goto('chrome://sandbox');
      const status = (await page.locator('body').innerText()).replace(/\s+/g, ' ');
      for (const feature of ['PID namespaces', 'Network namespaces', 'Seccomp-BPF sandbox']) {
        assert.ok(status.includes(`${feature} Yes`), status);
      }
      await page.goto('data:text/html,<button onclick="this.textContent=42">Run</button>');
      await page.getByRole('button').click();
      assert.equal(await page.locator('button').textContent(), '42');
      console.log(`${headless ? 'headless' : 'Xvfb'}: Chrome sandbox and Playwright OK`);
    } finally {
      await browser.close();
    }
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
JS
SCREEN
