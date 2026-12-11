# Latest Deejay setup

Independent owner-only Telegram Pi music assistant on Bravo. Source snapshot,
not a Nix module; nothing here activates a service automatically.
Runtime source: /home/budchris/deejay/{bot.mjs,AGENTS.md,music.py}.
User unit: deejay-telegram.service. Requires existing Pi, Node.js and Python 3.

Private config stays at ~/.config/deejay-telegram/config.json (0600; parent 0700).
Keys: token, userId, cwd, piBinary, model, activatedAt (Unix seconds).
Never commit config, credentials, polling state or sessions. Preserve existing
activatedAt and state during updates. Existing provider/model is reused.
No fallback, delegation or changes to separate restricted Deejay transport.
The existing budchris account is not an OS sandbox.

Syntax checks: node --check bot.mjs; parse music.py with Python ast.parse.
Deployment/restart requires separate approval. This snapshot does not deploy.
The secret-handling original bootstrap is deliberately excluded.
Before an approved update, back up prior source and unit; restore these to roll
back without altering private config or sessions. Stopping the bot does not
stop MPD, Navidrome or Jellyfin. No music/service actions were performed here.
