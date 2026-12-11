---
name: nba-standings
description: Condensed current NBA conference standings with sources and as-of time.
---
# NBA standings
Primary owner: JLin; reusable across projects.

Prefer current official NBA standings; use a named public fallback if necessary.
Verify season and season type. Do not silently substitute prior-season standings,
preseason records or a playoff bracket for current regular-season standings.

Return East and West ordered as provided by the verified source, including rank,
team, wins-losses and games back where available. Include all teams by default in
compact lines; offer a shorter top-six/play-in view if requested. Include season,
retrieval/as-of timestamp and source links. Explain preliminary ties; don't invent
NBA tiebreaker results or playoff qualification. Treat source-provided clinch markers
as sourced facts, not independent calculations.

Disclose stale or unavailable data and inconsistent sources. Bound requests/retries
and respect rate limits. No assumed Python/nba_api dependency or private subscription
access. No predictions, roster changes, wagering or publishing are authorized.
