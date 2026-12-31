#!/usr/bin/env bash
# Non-root init container. Install once into the PVC, never the host or image.
set -euo pipefail
umask 077
cd "$HOME"
root=$HOME/.local/share/t3-agent
bin=$HOME/.local/bin
mkdir -p "$root" "$bin" .t3/userdata .claude .codex .pi/agent .hermes projects
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
fetch() {
  curl --proto '=https' --proto-redir '=https' -fsSL --retry 3 --max-time 600 "$1" -o "$work/download"
  echo "$2  $work/download" | sha256sum --check --status
}

# Seed defaults only. Never replace logins, custom MCP entries or instructions.
for file in .claude/CLAUDE.md .codex/AGENTS.md .pi/agent/AGENTS.md .hermes/SOUL.md; do
  if [[ ! -e $file ]]; then install -m 0600 /opt/workspace/instructions.md "$file"; fi
done
if [[ ! -e .t3/userdata/settings.json ]]; then
  install -m 0600 /opt/workspace/t3-settings.json .t3/userdata/settings.json
fi
for file in .claude.json .pi/agent/mcp.json; do
  if [[ ! -e $file ]]; then
    echo '{"mcpServers":{"desktop":{"type":"stdio","command":"/opt/workspace/desktop","args":[]}}}' > "$file"
  fi
done
if [[ ! -e .codex/config.toml ]]; then
  printf '[mcp_servers.desktop]\ncommand = "/opt/workspace/desktop"\n' > .codex/config.toml
fi
if [[ ! -e .hermes/config.yaml ]]; then
  printf 'mcp_servers:\n  desktop:\n    command: /opt/workspace/desktop\n    args: []\n' > .hermes/config.yaml
fi
if [[ ! -e .profile ]]; then
  # Expand these in login shells, not during bootstrap.
  # shellcheck disable=SC2016
  echo 'export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$HOME/go/bin:$PATH"' > .profile
fi

# Upstream MIT-licensed t3os desktop server, in shared-screen mode (no systemd).
mcp=518d3c341c4ca380916f0f73d0eb2d3fadfa00248db34ce88cea2e42d097fab0
if [[ ! -f $root/desktop_mcp.py ]] || ! echo "$mcp  $root/desktop_mcp.py" | sha256sum --check --status; then
  fetch https://raw.githubusercontent.com/pingdotgg/t3os/d40d76f0d684dceb67251a382da00bfffab57d78/stick/root/usr/local/lib/t3os/desktop_mcp.py "$mcp"
  install -m 0600 "$work/download" "$root/desktop_mcp.py"
fi

if [[ ! -x $bin/t3 ]]; then
  echo 'Installing T3 Code 0.1.18'
  fetch https://github.com/pingdotgg/t3code/releases/download/v0.1.18/t3-0.1.18-linux-x64.tar.gz \
    f0e117ca1fd9319a6161db432f99db7f51ef26d59e1efdb5dd3001eab97f75b2
  dest=$HOME/.t3/runtime/versions/0.1.18
  mkdir -p "$dest"
  tar xzf "$work/download" -C "$dest" --strip-components=1
  "$dest/t3" --version
  echo 0.1.18 > "$dest/.install-complete"
  printf "#!/bin/sh\nexec '%s/t3' \"\$@\"\n" "$dest" > "$bin/.t3.new"
  chmod 0700 "$bin/.t3.new"
  mv -Tf "$bin/.t3.new" "$bin/t3"
  echo "$bin/t3" >> "$HOME/.t3/runtime/launchers"
fi

/opt/workspace/cli.sh install

# Use the official Nous release and its own dependency lock, not a namesake
# PyPI package. T3 uses stdio ACP; Hermes can start its own loopback worker.
revision=d8778557d325ba4ad5c7da02ec9717c7e7b72e66
hermes=$root/hermes-${revision:0:8}
if [[ ! -x $bin/hermes || ! -f $hermes/install-stamp.json ]]; then
  echo 'Installing Hermes Agent v1.1.2'
  fetch "https://codeload.github.com/NousResearch/hermes-agent/tar.gz/$revision" \
    edc01b99b4df89efab73c3e91d63f94e868a0cd0489844ebe51d9565f420a8c2
  mkdir -p "$hermes"
  tar xzf "$work/download" -C "$hermes" --strip-components=1
  (
    cd "$hermes"
    uv sync --frozen --no-dev --extra mcp --extra acp --python /usr/bin/python3 --quiet
    # Source tarballs have no git tags; supply upstream's verified release identity.
    .venv/bin/python scripts/write_install_stamp.py --output install-stamp.json \
      --commit "$revision" --commit-date 1798421244 --base-version 1.1.2 --distance 0 --update-mechanism external
    # Hermes checks its own locked tools independently of the system PATH.
    .venv/bin/hermes pm install --tools-only --without chromium --without cua-driver
    .venv/bin/hermes --version
    .venv/bin/hermes acp --check
  )
  ln -sfn "$hermes/.venv/bin/hermes" "$bin/hermes"
fi
for tool in t3 claude codex pi hermes; do test -x "$bin/$tool"; done
echo 'Workspace ready'
