#!/usr/bin/env bash
# Every data step of the weekly update, in order. The workflow runs it once,
# and scripts/push_latest.sh runs it again on the newest main when the
# week's changes no longer fit on top of what was pushed in the meantime.
#
# Reads MAX_AGE_DAYS and BACKFILL_LIMIT, the Spotify credentials and the
# YouTube Data API key (YOUTUBE_API_KEY).
set -uo pipefail

MAX_AGE_DAYS="${MAX_AGE_DAYS:-90}"
BACKFILL_LIMIT="${BACKFILL_LIMIT:-25}"

# Wikipedia is the "what exists" signal: it adds new films and moves
# released ones out of Forthcoming so the provider backfills below look for
# their albums. A Wikipedia outage must not block Spotify discovery.
echo "::group::Sync film list from Wikipedia discography"
python3 scripts/wikipedia_discography.py || echo "::warning::Wikipedia discography sync failed; continuing."
echo "::endgroup::"

# Who wrote each film's lyrics, read from the film articles found above.
echo "::group::Collect lyricists from Wikipedia"
python3 scripts/wikipedia_lyricists.py || echo "::warning::Lyricist collection failed; continuing."
echo "::endgroup::"

echo "::group::Discover new releases and resolve provider links"
python3 scripts/discover_albums.py \
  --max-age-days "$MAX_AGE_DAYS" \
  --reaudit \
  --link-film-singles \
  --backfill-spotify \
  --backfill-apple \
  --backfill-youtube-music \
  --upgrade-youtube-music-links \
  --backfill-dates \
  --backfill-artwork \
  --backfill-credits \
  --backfill-limit "$BACKFILL_LIMIT" \
  --relocate-forthcoming \
  --graduate-forthcoming || exit 1
echo "::endgroup::"

# Each song's YouTube video, for the site's player. Official YouTube Data
# API; skipped without the YOUTUBE_API_KEY secret. A failure here must not
# block the rest of the update.
echo "::group::Find songs' YouTube videos"
python3 scripts/youtube_tracks.py || echo "::warning::YouTube song lookup failed; continuing."
echo "::endgroup::"

echo "::group::Rebuild generated site data"
python3 scripts/build.py --resolve-spotify-albums || exit 1
echo "::endgroup::"
