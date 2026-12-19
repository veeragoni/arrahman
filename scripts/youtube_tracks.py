#!/usr/bin/env python3
"""Find each song's YouTube video for albums linked on YouTube Music or
YouTube, through the official YouTube Data API v3, so the site's player can
play songs with YouTube.

Reads the API key from YOUTUBE_API_KEY (a repository secret in the weekly
workflow); without it the script does nothing. The key is only ever sent
to the API: it is never printed, and request addresses that carry it are
never logged.

What it fetches, into data/cache/youtube-tracks.json (keyed by the album's
link, like the other caches):

- A playlist link (YouTube Music album playlists, "OLAK5uy_…"): the
  playlist's videos and their titles. 1 quota unit per 50 songs.
- An album page link (music.youtube.com/browse/MPREb_…), which the API
  cannot open: a search for the album's official playlist (100 units),
  checked to be that very album, and against its song titles, before it is
  trusted (another artist's album can share both names). The
  weekly update replaces such links with playlist links where it can
  (discover_albums.py --upgrade-youtube-music-links), so this is rare.
- A single-song watch link needs nothing; the site reads the video id from
  the link itself.

The free daily quota is 10,000 units; --budget keeps each run inside it,
and what is left over is picked up by the next run. build.py lines the
videos up with the album's songs by title (apply_youtube_tracks).
"""

from __future__ import annotations

import argparse
from datetime import date, datetime
import json
import os
from pathlib import Path
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import build
import discover_albums

CACHE = build.CACHE_DIR / "youtube-tracks.json"
API = "https://www.googleapis.com/youtube/v3/"
SEARCH_COST = 100
LIST_COST = 1
DEFAULT_BUDGET = 9000
# How long a found playlist is trusted before it is read again (albums
# gain or lose songs rarely), and how long to wait before searching again
# for an album that was not found.
REFRESH_DAYS = 120
RETRY_MISSING_DAYS = 30
# A searched playlist must have at least this share of the album's songs.
MIN_TITLE_MATCH = 0.5
UNAVAILABLE_TITLES = {"deleted video", "private video"}


class QuotaExceeded(Exception):
    pass


class Budget:
    def __init__(self, units):
        self.left = units

    def spend(self, units):
        if self.left < units:
            raise QuotaExceeded()
        self.left -= units


def api_get(endpoint, params, key, budget, cost):
    """One API request. Errors name the endpoint, never the address (it
    carries the key)."""
    budget.spend(cost)
    query = urllib.parse.urlencode({**params, "key": key})
    request = urllib.request.Request(API + endpoint + "?" + query, headers={
        "Accept": "application/json",
        "User-Agent": "arrahman-discography-youtube-tracks/1.0",
    })
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        reason = ""
        try:
            reason = json.loads(error.read().decode("utf-8"))["error"]["errors"][0]["reason"]
        except Exception:
            pass
        if error.code == 403 and reason in {"quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded"}:
            raise QuotaExceeded() from None
        if error.code == 404:
            return None
        raise RuntimeError(f"YouTube {endpoint} request failed: HTTP {error.code} {reason}".strip()) from None


def playlist_id(url):
    match = re.search(r"[?&]list=([\w-]+)", url or "")
    return match.group(1) if match else ""


def video_id(url):
    match = re.search(r"[?&]v=([\w-]{11})", url or "") or re.search(r"youtu\.be/([\w-]{11})", url or "")
    return match.group(1) if match else ""


def playlist_items(pid, key, budget):
    """The playlist's playable videos, in order, as (video id, title)."""
    items, token = [], ""
    while True:
        params = {"part": "snippet", "maxResults": 50, "playlistId": pid}
        if token:
            params["pageToken"] = token
        page = api_get("playlistItems", params, key, budget, LIST_COST)
        if not page:
            return items
        for item in page.get("items", []):
            snippet = item.get("snippet", {})
            vid = snippet.get("resourceId", {}).get("videoId", "")
            title = snippet.get("title", "")
            if vid and title.strip().lower() not in UNAVAILABLE_TITLES:
                items.append((vid, title))
        token = page.get("nextPageToken", "")
        if not token:
            return items


song_key = build.youtube_song_key


def title_overlap(ours, theirs):
    """The share of our song titles found among theirs."""
    if not ours:
        return 0.0
    keys = {song_key(title) for title in theirs}
    return sum(1 for title in ours if song_key(title) in keys) / len(ours)


def official(pid):
    """YouTube Music's own album playlists; fan-made ones are not trusted."""
    return pid.startswith("OLAK5uy_")


def find_album_playlist(url, subject, target, key, budget, ytmusic):
    """Search for the album's official playlist and keep the first one
    whose songs are the album's songs, on the very album page we link."""
    album = discover_albums.YTMUSIC_BROWSE_PATTERN.match(url)
    if not album:
        return "", []
    title = target.get("title") or subject.get("label", "")
    ours = target.get("tracks", [])
    query = f"{title} A. R. Rahman {target.get('language', '')}".strip()
    found = api_get("search", {"part": "snippet", "type": "playlist", "maxResults": 5, "q": query}, key, budget, SEARCH_COST) or {}
    wanted = song_key(title)
    for result in found.get("items", []):
        pid = result.get("id", {}).get("playlistId", "")
        name = song_key(result.get("snippet", {}).get("title", ""))
        if not pid or not official(pid) or wanted not in name:
            continue
        if album.group(1) not in ytmusic.playlist_album_ids(pid):
            continue
        items = playlist_items(pid, key, budget)
        if not items:
            continue
        if ours and title_overlap(ours, [t for _v, t in items]) < MIN_TITLE_MATCH:
            continue
        # With no song list of our own, the playlist's name must be the album's.
        if not ours and name not in {wanted, "album " + wanted}:
            continue
        return pid, items
    return "", []


def album_targets():
    """Every album link on YouTube Music or YouTube, with what the build
    knows about the album (its title, language and song list)."""
    categories = build.load_source_categories()
    build.apply_cached_links(categories, build.load_link_cache(build.LINK_CACHE))
    build.apply_credits(categories)
    seen = set()
    for subject, target in build.iter_link_targets(categories):
        links = target.get("links", {})
        for provider in ("youtubeMusic", "youtube"):
            url = links.get(provider, "")
            if url and url not in seen and not video_id(url):
                seen.add(url)
                yield url, subject, target


def age_days(record):
    try:
        return (date.today() - datetime.strptime(record.get("checked", ""), "%Y-%m-%d").date()).days
    except ValueError:
        return 10 ** 6


def due(record):
    if not record:
        return True
    if record.get("missing"):
        return age_days(record) >= RETRY_MISSING_DAYS
    return age_days(record) >= REFRESH_DAYS


def load_cache(path=CACHE):
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("byUrl"), dict):
            return data
    return {"byUrl": {}}


def save_cache(cache, path=CACHE):
    cache["byUrl"] = dict(sorted(cache["byUrl"].items()))
    path.write_text(json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def update(cache, targets, key, budget, pause=0.2):
    """Fetch what is due, playlists (cheap) before searches. Returns
    (found, missing, stopped early for quota)."""
    by_url = cache["byUrl"]
    ytmusic = discover_albums.YouTubeMusicClient()
    due_targets = [(url, subject, target) for url, subject, target in targets if due(by_url.get(url))]
    due_targets.sort(key=lambda entry: (not playlist_id(entry[0]), entry[0] in by_url))
    found = missing = 0
    today = date.today().isoformat()
    for url, subject, target in due_targets:
        try:
            pid = playlist_id(url)
            if pid:
                items, source = playlist_items(pid, key, budget), "playlist"
            else:
                pid, items = find_album_playlist(url, subject, target, key, budget, ytmusic)
                source = "search"
        except QuotaExceeded:
            return found, missing, True
        if items:
            by_url[url] = {"source": source, "playlistId": pid, "tracks": [t for _v, t in items],
                           "videoIds": [v for v, _t in items], "checked": today}
            found += 1
        else:
            by_url[url] = {"missing": True, "checked": today}
            missing += 1
        if pause:
            time.sleep(pause)
    return found, missing, False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--budget", type=int, default=DEFAULT_BUDGET, help="Most quota units to spend this run")
    parser.add_argument("--cache", default=str(CACHE), help="Where the found videos are kept")
    parser.add_argument("--dry-run", action="store_true", help="Look up and report, but do not save")
    args = parser.parse_args(argv)

    key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if not key:
        print("Skipping YouTube songs: YOUTUBE_API_KEY is not set.")
        return 0
    path = Path(args.cache)
    cache = load_cache(path)
    budget = Budget(args.budget)
    targets = list(album_targets())
    # Links the site no longer has (an album page replaced by its playlist)
    # are forgotten.
    # Fan-made playlists found by earlier searches are dropped too.
    linked = {url for url, _subject, _target in targets}
    cache["byUrl"] = {url: record for url, record in cache["byUrl"].items()
                      if url in linked and not (record.get("source") == "search" and not official(record.get("playlistId", "")))}
    try:
        found, missing, stopped = update(cache, targets, key, budget)
    finally:
        if not args.dry_run:
            save_cache(cache, path)
    print(f"✓ YouTube songs: {found} albums found, {missing} not found, "
          f"{args.budget - budget.left} quota units used{' (stopped at the budget; the rest next run)' if stopped else ''}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
