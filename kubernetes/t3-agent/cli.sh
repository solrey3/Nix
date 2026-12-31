#!/usr/bin/env bash
# Install each CLI in a separate prefix. Publish only after the new binary runs.
set -euo pipefail
umask 077
cd "$HOME"
root=$HOME/.local/share/t3-agent
bin=$HOME/.local/bin
mkdir -p "$root" "$bin"

install_cli() (
  set -e
  name=$1 package=$2 version=$3
  if [[ $version == latest ]]; then
    version=$(npm view "$package@latest" version)
  elif [[ -x $bin/$name ]]; then
    return 0 # Never downgrade an hourly update or overwrite a user upgrade.
  fi
  [[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
  dest=$root/$name-$version
  [[ $(readlink "$bin/$name" || :) != "$dest/bin/$name" || ! -x $bin/$name ]] || return 0
  echo "Installing $name $version"
  scripts=--ignore-scripts
  if [[ $name == claude ]]; then scripts=--allow-scripts=@anthropic-ai/claude-code; fi
  npm install --global --prefix "$dest" --no-audit --no-fund --no-update-notifier "$scripts" "$package@$version"
  "$dest/bin/$name" --version >/dev/null
  previous=$(readlink "$bin/$name" || :)
  ln -sfn "$dest/bin/$name" "$bin/.$name.new"
  mv -Tf "$bin/.$name.new" "$bin/$name"
  # Keep the previous version for in-flight sessions and rollback.
  for old in "$root/$name-"*; do
    [[ ${old##*/} =~ ^$name-[0-9]+\.[0-9]+\.[0-9]+$ ]] || continue
    if [[ -x $old/bin/$name && $old != "$dest" && $old/bin/$name != "$previous" ]]; then
      rm -rf -- "$old"
    fi
  done
)

case ${1:-} in
  install)
    install_cli claude @anthropic-ai/claude-code 2.1.358
    install_cli codex @openai/codex 0.180.0
    install_cli pi @earendil-works/pi-coding-agent 1.12.0
    ;;
  update)
    # Use separate invocations so a failed download cannot publish a broken CLI.
    failed=0
    for name in claude codex; do
      if ! timeout 10m /opt/workspace/cli.sh "$name" >/dev/null 2>&1; then
        echo "$name update failed; keeping installed version" >&2
        failed=1
      fi
    done
    exit "$failed"
    ;;
  claude) install_cli claude @anthropic-ai/claude-code latest ;;
  codex) install_cli codex @openai/codex latest ;;
  *) exit 2 ;;
esac
