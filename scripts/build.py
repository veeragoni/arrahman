#!/usr/bin/env python3
"""
Build a single-file HTML bundle from the multi-file source.

Usage:
    python3 scripts/build.py            # produces dist/arrahman-discography.html
    python3 scripts/build.py --output custom.html
    python3 scripts/build.py --resolve-spotify-albums
    python3 scripts/build.py --resolve-links
"""

import sys
import argparse
import base64
from dataclasses import dataclass
from difflib import SequenceMatcher
from datetime import datetime, timezone
from html.parser import HTMLParser
import json
import math
import os
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
# Layout: data/source is the only hand-edited data; data/cache holds lookups
# fetched by scripts; data/state is bot bookkeeping; dist/ is build output
# and is not committed.
DATA_DIR = ROOT / "data"
SOURCE_DIR = DATA_DIR / "source"
CACHE_DIR = DATA_DIR / "cache"
STATE_DIR = DATA_DIR / "state"
DIST_DIR = ROOT / "dist"
DATA_JSON = DIST_DIR / "discography.json"
LINK_CACHE = CACHE_DIR / "provider-links.json"
ARTWORK_CACHE = CACHE_DIR / "artwork.json"
CREDITS_CACHE = CACHE_DIR / "credits.json"
YOUTUBE_TRACKS_CACHE = CACHE_DIR / "youtube-tracks.json"
WIKIPEDIA_SNAPSHOT = CACHE_DIR / "wikipedia-discography.json"
APP_JS = ROOT / "app.js"
INDEX_HTML = ROOT / "index.html"
DEFAULT_OUT = DIST_DIR / "arrahman-discography.html"
PROVIDERS = ["spotify", "youtubeMusic", "appleMusic", "youtube", "web"]
DEFAULT_PROVIDERS = ["spotify", "youtubeMusic", "appleMusic", "youtube"]
GOOGLE_CSE_ENDPOINT = "https://www.googleapis.com/customsearch/v1"
DUCKDUCKGO_HTML_ENDPOINT = "https://duckduckgo.com/html/"
SPOTIFY_TOKEN_ENDPOINT = "https://accounts.spotify.com/api/token"
SPOTIFY_SEARCH_ENDPOINT = "https://api.spotify.com/v1/search"
PROVIDER_SEARCH_SITES = {
    "spotify": "open.spotify.com",
    "youtubeMusic": "music.youtube.com",
    "appleMusic": "music.apple.com",
    "youtube": "youtube.com/watch",
}
PROVIDER_URL_PATTERNS = {
    "spotify": re.compile(r"^https://open\.spotify\.com/(album|track|playlist)/"),
    "youtubeMusic": re.compile(r"^https://music\.youtube\.com/(watch|playlist|browse)"),
    "appleMusic": re.compile(r"^https://music\.apple\.com/"),
    "youtube": re.compile(r"^https://(www\.)?(youtube\.com/(watch|playlist)|youtu\.be/)"),
    "web": re.compile(r"^https?://"),
}


@dataclass
class SpotifyAlbumResolution:
    url: Optional[str]
    query: str
    candidate_count: int = 0
    best_name: str = ""
    best_score: int = -1
    best_url: str = ""
FILM_SOUNDTRACK_URL_PATTERNS = {
    "spotify": re.compile(r"^https://open\.spotify\.com/album/"),
    # YouTube Music often has a film's soundtrack only as a jukebox video,
    # so a watch link is accepted there as well as an album or playlist.
    "youtubeMusic": re.compile(r"^https://music\.youtube\.com/(watch|playlist|browse)"),
    "appleMusic": re.compile(r"^https://music\.apple\.com/.*/album/"),
}
COMMON_TITLE_TOKENS = {
    "and", "feat", "film", "from", "movie", "music", "original", "picture",
    "score", "single", "song", "songs", "soundtrack", "the", "version", "with",
    "hindi", "kannada", "malayalam", "marathi", "tamil", "telugu",
    # Sequel markers: Wikipedia titles a film "Ramayana: Part 1" while its
    # albums are just "Ramayana (Original Motion Picture Soundtrack)".
    "part", "chapter",
}
SPOTIFY_LANGUAGE_ALIASES = {
    "tamil": {"tamil", "tamizh", "thamizh", "thamizha"},
    "telugu": {"telugu"},
    "hindi": {"hindi"},
    "malayalam": {"malayalam"},
    "marathi": {"marathi"},
    "kannada": {"kannada"},
}
FILM_LINK_AUDIT_EXCLUDED_SUBSECTIONS = {"forthcoming", "announced", "no-updates"}
NONFILM_LINK_AUDIT_SUBSECTIONS = {"albums", "singles"}


def compact_empty(value):
    return {key: item for key, item in value.items() if item not in ({}, [], "", None)}


def normalize_links(value):
    if not value:
        return {}
    return {
        provider: url
        for provider, url in value.items()
        if provider in PROVIDERS and isinstance(url, str) and url.strip()
    }


def normalize_link_overrides(value, links):
    """Providers a maintainer has vouched for on this row: kept only where
    the row actually has that link."""
    if not isinstance(value, list):
        return []
    return [provider for provider in value if provider in PROVIDERS and links.get(provider)]


def normalize_search_text(value):
    text = str(value or "")
    text = text.replace("–", " ").replace("—", " ").replace("&", " and ")
    text = unicodedata.normalize("NFKD", text)
    text = text.encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^a-zA-Z0-9]+", " ", text).lower()
    return " ".join(text.split())


# A. R. Rahman as providers spell him ("A.R. Rahman", "AR Rahman", "A. R.
# Rahman"), matched as a whole name and never as a bare "rahman": "Anisur
# Rahman Rana", or a song called "... Wali Rahmani", is someone else's release.
RAHMAN_NAME_PATTERN = re.compile(r"\ba ?r ?rahman\b|\ballah ?rakha ?rahman\b")


def names_rahman(text):
    return bool(RAHMAN_NAME_PATTERN.search(normalize_search_text(text)))


# His profile on each provider. Every provider has other profiles with the
# same name (Spotify 6jMPDgDop4FIHMm642o27B, Apple Music 1892019945, YouTube
# Music UCQX_TMHDcecSFW3HReIs7-A, ...), so he is told by id, not by name.
RAHMAN_SPOTIFY_ARTIST_ID = "1mYsTxnqsietFxj1OgoGbG"
RAHMAN_APPLE_ARTIST_ID = "3249567"
RAHMAN_YTMUSIC_CHANNEL_ID = "UCtJe0RYzgPddQXKtWduxz_w"


def spotify_credits_rahman(artists):
    """True when a Spotify artist list credits A. R. Rahman himself. The name
    only counts for an artist listed without an id."""
    return any(
        artist["id"] == RAHMAN_SPOTIFY_ARTIST_ID if artist.get("id") else names_rahman(artist.get("name", ""))
        for artist in artists or []
        if isinstance(artist, dict)
    )


def slugify(value):
    return normalize_search_text(value).replace(" ", "-")


def extract_year(value):
    match = re.search(r"(?:19|20)\d{2}", str(value or ""))
    return int(match.group(0)) if match else None


def language_key(value):
    normalized = normalize_search_text(value)
    for key, aliases in SPOTIFY_LANGUAGE_ALIASES.items():
        if normalized == key or normalized in aliases:
            return key
    return ""


def detected_spotify_languages(value):
    normalized = normalize_search_text(value)
    if not normalized:
        return set()
    tokens = set(normalized.split())
    detected = set()
    for key, aliases in SPOTIFY_LANGUAGE_ALIASES.items():
        for alias in aliases:
            normalized_alias = normalize_search_text(alias)
            if not normalized_alias:
                continue
            if " " in normalized_alias:
                if normalized_alias in normalized:
                    detected.add(key)
                    break
            elif normalized_alias in tokens:
                detected.add(key)
                break
    return detected


def spotify_expected_language(subject):
    language = language_key(subject.get("language", ""))
    if language:
        return language
    detected = detected_spotify_languages(subject.get("label", ""))
    return next(iter(sorted(detected)), "")


def should_audit_missing_direct_links(subject):
    category_id = subject.get("categoryId")
    subsection_id = subject.get("subsectionId")
    if category_id == "films":
        return subsection_id not in FILM_LINK_AUDIT_EXCLUDED_SUBSECTIONS
    if category_id == "nonfilm":
        return subsection_id in NONFILM_LINK_AUDIT_SUBSECTIONS
    return False


def subject_cache_key(subject):
    return "|".join([
        subject.get("categoryId", ""),
        subject.get("subsectionId", ""),
        subject.get("type", ""),
        slugify(subject.get("label", "")),
        slugify(subject.get("language", "")),
        str(subject.get("year") or ""),
    ])


def provider_url_allowed(provider, url, subject=None, override=False):
    """Whether a link is the kind this entry takes. Films want an album; a
    maintainer's override (``linkOverrides`` on the row) accepts any link
    from that provider, such as a playlist for a soundtrack with no album."""
    subject = subject or {}
    film_rule = subject.get("categoryId") == "films" and not override
    pattern = FILM_SOUNDTRACK_URL_PATTERNS.get(provider) if film_rule else None
    pattern = pattern or PROVIDER_URL_PATTERNS.get(provider)
    return bool(pattern and isinstance(url, str) and pattern.search(url))


def title_tokens(label):
    return [
        token
        for token in normalize_search_text(label).split()
        if len(token) >= 3 and token not in COMMON_TITLE_TOKENS
    ]


SEQUEL_SUFFIX_PATTERN = re.compile(r"\s+(?:part|chapter)\s+(?:\d+|one|two|three|i{1,3})$")


def label_in_name(label, name):
    """True when an album name contains the entry's title, with or without
    a trailing sequel marker ("Ramayana: Part 1" is found in "Ramayana
    (Original Motion Picture Soundtrack)")."""
    # An extras row is found by its film's title; the suffix is checked
    # separately, by kind.
    normalized_label = normalize_search_text(base_title(label))
    normalized_name = normalize_search_text(name)
    if not normalized_label:
        return False
    if normalized_label in normalized_name:
        return True
    base = SEQUEL_SUFFIX_PATTERN.sub("", normalized_label)
    return base != normalized_label and len(base) >= 4 and base in normalized_name


# A film's tile lists more than its soundtrack albums: a background score,
# an instrumental album or a dialogues album gets a row of its own, marked
# by a suffix on the row's title — "Padaiyappa (Background Score)".
EXTRA_SUFFIXES = {
    "score": "Background Score",
    "instrumental": "Instrumental",
    "dialogues": "Dialogues",
}
_EXTRA_TITLE_PATTERN = re.compile(
    r"\s*[\(\[]\s*(background score|original score|score|bgm|instrumentals?|dialogues?)\s*[\)\]]\s*$",
    re.IGNORECASE,
)


# A background score or an instrumental album has no words, so it has no
# language: a film carries one such row, not one per language it was dubbed in.
LANGUAGELESS_KINDS = {"score", "instrumental"}


def is_languageless(title):
    return version_kind(title) in LANGUAGELESS_KINDS


def version_kind(title):
    """"score", "instrumental" or "dialogues" for an extras row, "" for a
    soundtrack album row."""
    match = _EXTRA_TITLE_PATTERN.search(str(title or ""))
    if not match:
        return ""
    word = match.group(1).lower()
    if word.startswith("instrumental"):
        return "instrumental"
    if word.startswith("dialogue"):
        return "dialogues"
    return "score"


def base_title(title):
    """A row's title without its extras suffix."""
    return _EXTRA_TITLE_PATTERN.sub("", str(title or "")).strip()


def extra_title(title, kind):
    """The row title for a film's extras album of the given kind."""
    return f"{base_title(title)} ({EXTRA_SUFFIXES[kind]})"


def album_kind(name):
    """What a provider calls an album, judged from its name alone: a score
    ("Original Background Score", "BGM"), an instrumental album, a dialogues
    album, or "" for a regular soundtrack."""
    tokens = set(normalize_search_text(name).split())
    if "dialogues" in tokens or "dialogue" in tokens:
        return "dialogues"
    # Labels in this catalogue release the background score as "<Film> OST"
    # ("Kadhalikka Neramillai Ost", "Padaiyappa - OST"); the song albums are
    # spelled out as "Original Motion Picture Soundtrack".
    if "score" in tokens or "bgm" in tokens or "ost" in tokens:
        return "score"
    if "instrumental" in tokens or "instrumentals" in tokens:
        return "instrumental"
    return ""


DERIVATIVE_TOKENS = {"cover", "covers", "karaoke", "tribute"}


def kinds_agree(label, album_name):
    """A score album belongs on a score row and a soundtrack on a soundtrack
    row; linking one to the other is the mistake this guards against. Cover
    versions, karaoke and tributes belong on neither."""
    if set(normalize_search_text(album_name).split()) & DERIVATIVE_TOKENS:
        return False
    return version_kind(label) == album_kind(album_name)


def title_token_match_score(label, haystack):
    tokens = title_tokens(label)
    if not tokens:
        return 0

    haystack_tokens = set(normalize_search_text(haystack).split())
    matched = sum(1 for token in tokens if token in haystack_tokens)
    required = len(tokens) if len(tokens) <= 2 else math.ceil(len(tokens) * 0.6)
    if matched < required:
        return -1
    return matched * 20


def provider_candidate_score(provider, subject, item):
    url = item.get("link", "")
    if not provider_url_allowed(provider, url, subject):
        return -1

    haystack = " ".join([
        item.get("title", ""),
        item.get("snippet", ""),
        url,
    ])
    # Web results carry no artist id; the least they must do is name him.
    if not names_rahman(haystack):
        return -1
    if provider == "spotify":
        expected_language = spotify_expected_language(subject)
        detected_languages = detected_spotify_languages(haystack)
        if expected_language and detected_languages and expected_language not in detected_languages:
            return -1
        if subject.get("languageEvidenceRequired") and expected_language and expected_language not in detected_languages:
            return -1

    score = title_token_match_score(subject.get("label", ""), haystack)
    if score < 0:
        return -1

    normalized_haystack = normalize_search_text(haystack)
    normalized_label = normalize_search_text(subject.get("label", ""))
    if normalized_label and normalized_label in normalized_haystack:
        score += 30
    score += 25
    if subject.get("year") and str(subject["year"]) in normalized_haystack:
        score += 10
    if provider == "spotify" and "/album/" in url:
        score += 10
    return score


def pick_provider_link(provider, subject, items):
    best_url = None
    best_score = -1
    for item in items:
        score = provider_candidate_score(provider, subject, item)
        if score > best_score:
            best_url = item.get("link")
            best_score = score
    return best_url if best_score >= 0 else None


def spotify_album_url(album):
    external_urls = album.get("external_urls") if isinstance(album, dict) else {}
    return external_urls.get("spotify", "") if isinstance(external_urls, dict) else ""


def spotify_album_artist_text(album):
    artists = album.get("artists", []) if isinstance(album, dict) else []
    if not isinstance(artists, list):
        return ""
    return " ".join(
        artist.get("name", "")
        for artist in artists
        if isinstance(artist, dict)
    )


def spotify_album_tracks_credit_rahman(album):
    tracks = album.get("tracks", {}) if isinstance(album, dict) else {}
    items = tracks.get("items", []) if isinstance(tracks, dict) else tracks
    if not isinstance(items, list):
        return False
    return any(
        spotify_credits_rahman(track.get("artists"))
        for track in items
        if isinstance(track, dict)
    )


def spotify_album_track_text(album):
    if not isinstance(album, dict):
        return ""
    tracks = album.get("tracks", {})
    items = tracks.get("items", []) if isinstance(tracks, dict) else tracks
    if not isinstance(items, list):
        return ""
    return " ".join(
        track.get("name", "")
        for track in items
        if isinstance(track, dict)
    )


def spotify_album_score(subject, album, any_kind=False):
    url = spotify_album_url(album)
    if not provider_url_allowed("spotify", url, subject):
        return -1

    name = album.get("name", "") if isinstance(album, dict) else ""
    # ``any_kind`` is for finding which film an extras album belongs to.
    if not any_kind and not kinds_agree(subject.get("label", ""), name):
        return -1
    artist_text = spotify_album_artist_text(album)
    # His album, not another artist's that shares the title or his name.
    his_album = spotify_credits_rahman(album.get("artists"))
    if not his_album and not spotify_album_tracks_credit_rahman(album):
        return -1
    haystack = " ".join([
        name,
        artist_text,
        album.get("release_date", ""),
        album.get("label", ""),
        spotify_album_track_text(album),
    ])
    expected_language = spotify_expected_language(subject)
    detected_languages = detected_spotify_languages(haystack)
    if expected_language and detected_languages and expected_language not in detected_languages:
        return -1
    if subject.get("languageEvidenceRequired") and expected_language and expected_language not in detected_languages:
        return -1

    score = title_token_match_score(subject.get("label", ""), haystack)
    if score < 0:
        return -1

    normalized_name = normalize_search_text(name)
    normalized_haystack = normalize_search_text(haystack)
    normalized_label = normalize_search_text(subject.get("label", ""))
    if label_in_name(subject.get("label", ""), name):
        score += 50
    if his_album:
        score += 30
    if any(term in normalized_haystack for term in ("soundtrack", "motion picture", "original score", "ost")):
        score += 20

    album_type = normalize_search_text(album.get("album_type", ""))
    if album_type == "album":
        score += 10
    elif album_type == "compilation":
        score -= 10

    total_tracks = album.get("total_tracks")
    if isinstance(total_tracks, int) and total_tracks >= 3:
        score += 10

    release_year = extract_year(album.get("release_date", ""))
    subject_year = subject.get("versionYear") or extract_year(subject.get("date", "")) or subject.get("year")
    if release_year and subject_year:
        delta = abs(int(release_year) - int(subject_year))
        if delta == 0:
            score += 15
        elif delta <= 1:
            score += 8

    if expected_language and expected_language in detected_languages:
        score += 20

    return score


def pick_spotify_album_link(subject, albums, minimum_score=80):
    return spotify_album_resolution(subject, albums, minimum_score=minimum_score).url


def spotify_album_resolution(subject, albums, query="", minimum_score=80):
    best_url = None
    best_score = -1
    best_name = ""
    for album in albums:
        score = spotify_album_score(subject, album)
        if score > best_score:
            best_url = spotify_album_url(album)
            best_score = score
            best_name = album.get("name", "") if isinstance(album, dict) else ""
    return SpotifyAlbumResolution(
        url=best_url if best_url and best_score >= minimum_score else None,
        query=query,
        candidate_count=len(albums),
        best_name=best_name,
        best_score=best_score,
        best_url=best_url or "",
    )


def spotify_album_queries(subject):
    label = subject.get("label", "")
    language = subject.get("language", "")
    query_parts = [
        f'album:"{label}" artist:"A.R. Rahman"',
        f'"{label}" "A.R. Rahman" "Original Motion Picture Soundtrack"',
        f'"{label}" "A R Rahman" album',
    ]
    if language and language not in {"Other", "Version"}:
        query_parts.insert(1, f'"{label}" "{language}" "A.R. Rahman"')
    return query_parts


class SpotifyAlbumResolver:
    def __init__(self, client_id=None, client_secret=None, market="IN"):
        self.client_id = client_id or os.environ.get("SPOTIFY_CLIENT_ID")
        self.client_secret = client_secret or os.environ.get("SPOTIFY_CLIENT_SECRET")
        self.market = market
        self._access_token = None

    @property
    def available(self):
        return bool(self.client_id and self.client_secret)

    def access_token(self):
        if self._access_token:
            return self._access_token

        credentials = f"{self.client_id}:{self.client_secret}".encode("utf-8")
        request = urllib.request.Request(
            SPOTIFY_TOKEN_ENDPOINT,
            data=urllib.parse.urlencode({"grant_type": "client_credentials"}).encode("utf-8"),
            headers={
                "Authorization": "Basic " + base64.b64encode(credentials).decode("ascii"),
                "Content-Type": "application/x-www-form-urlencoded",
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
        self._access_token = payload["access_token"]
        return self._access_token

    def search_albums(self, query):
        params = {
            "q": query,
            "type": "album",
            "limit": 10,
        }
        if self.market:
            params["market"] = self.market
        request = urllib.request.Request(
            f"{SPOTIFY_SEARCH_ENDPOINT}?{urllib.parse.urlencode(params)}",
            headers={
                "Authorization": f"Bearer {self.access_token()}",
                "User-Agent": "arrahman-discography-spotify-resolver/1.0",
            },
        )
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
        return payload.get("albums", {}).get("items", [])

    def resolve_album(self, subject):
        albums = []
        seen_urls = set()
        last_query = ""
        for query in spotify_album_queries(subject):
            last_query = query
            for album in self.search_albums(query):
                url = spotify_album_url(album)
                if url and url not in seen_urls:
                    albums.append(album)
                    seen_urls.add(url)
        return spotify_album_resolution(subject, albums, query=last_query)


def normalize_sources(value):
    if not value:
        return []
    if isinstance(value, list):
        return value
    return [value]


def normalize_providers(value):
    if not value:
        return DEFAULT_PROVIDERS
    return [provider for provider in value if provider in PROVIDERS]


def load_link_cache(path=LINK_CACHE):
    if not path.exists():
        return {"schemaVersion": 1, "links": {}}
    cache = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(cache, dict):
        return {"schemaVersion": 1, "links": {}}
    cache.setdefault("schemaVersion", 1)
    cache.setdefault("links", {})
    return cache


def save_link_cache(cache, path=LINK_CACHE):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cache, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def iter_link_targets(categories):
    for category in categories:
        for subsection in category.get("subsections", []):
            for index, item in enumerate(subsection.get("items", []), start=1):
                base = {
                    "categoryId": category["id"],
                    "category": category["title"],
                    "subsectionId": subsection["id"],
                    "subsection": subsection["title"],
                    "entryIndex": index,
                }
                if item.get("type") == "film":
                    versions = item.get("versions", [])
                    title_languages = {}
                    for version in versions:
                        title = slugify(version.get("title", ""))
                        language = language_key(version.get("language", ""))
                        if title and language:
                            title_languages.setdefault(title, set()).add(language)
                    language_evidence_titles = {
                        title
                        for title, languages in title_languages.items()
                        if len(languages) > 1
                    }
                    for version_index, version in enumerate(versions, start=1):
                        yield {
                            **base,
                            "type": "filmVersion",
                            "versionIndex": version_index,
                            "label": version.get("title", ""),
                            "language": version.get("language", ""),
                            "year": item.get("year"),
                            "date": version.get("date", ""),
                            "versionYear": extract_year(version.get("date", "")) or item.get("year"),
                            "providers": version.get("providers") or item.get("providers") or subsection.get("providers") or DEFAULT_PROVIDERS,
                            "languageEvidenceRequired": slugify(version.get("title", "")) in language_evidence_titles,
                        }, version
                else:
                    yield {
                        **base,
                        "type": "work",
                        "label": item.get("title", ""),
                        "language": "",
                        "year": item.get("year"),
                        "date": item.get("date", ""),
                        "versionYear": extract_year(item.get("date", "")) or item.get("year"),
                        "providers": item.get("providers") or subsection.get("providers") or DEFAULT_PROVIDERS,
                        "languageEvidenceRequired": False,
                    }, item
                # Songs released on their own, linked to the film (a
                # forthcoming film is still a plain work entry).
                languages = {language_key(row.get("language", "")) for row in item.get("versions", []) + item.get("singles", [])}
                for single_index, single in enumerate(item.get("singles", []), start=1):
                    yield {
                        **base,
                        "type": "filmSingle",
                        "singleIndex": single_index,
                        "label": single.get("title", ""),
                        "language": single.get("language", ""),
                        "year": extract_year(single.get("date", "")) or item.get("year"),
                        "date": single.get("date", ""),
                        "versionYear": extract_year(single.get("date", "")) or item.get("year"),
                        "providers": single.get("providers") or item.get("providers") or subsection.get("providers") or DEFAULT_PROVIDERS,
                        # The same song comes out once per language.
                        "languageEvidenceRequired": len(languages - {""}) > 1,
                    }, single


def apply_cached_links(categories, cache):
    cached_links = cache.get("links", {})
    for subject, target in iter_link_targets(categories):
        cached_subject = cached_links.get(subject_cache_key(subject), {})
        for provider, record in cached_subject.get("providers", {}).items():
            url = record.get("url") if isinstance(record, dict) else record
            links = target.get("links", {})
            if provider in subject["providers"] and url and provider_url_allowed(provider, url, subject) and not links.get(provider):
                target.setdefault("links", {})[provider] = url


def apply_artwork(categories, path=ARTWORK_CACHE):
    """Attach cached album cover URLs to entries by their provider links."""
    if not path.exists():
        return
    cache = json.loads(path.read_text(encoding="utf-8"))
    by_url = cache.get("byUrl", {}) if isinstance(cache, dict) else {}
    if not by_url:
        return
    for subject, target in iter_link_targets(categories):
        links = target.get("links", {})
        art = (
            by_url.get((links.get("spotify") or "").split("?")[0])
            or by_url.get(links.get("appleMusic", ""))
        )
        if art:
            target["art"] = art


def title_occurrences(names, key_of=None):
    """(title key, how many times that title has come up so far) for each
    name, so two different songs that share a title stay apart."""
    key_of = key_of or slugify
    counts = {}
    keys = []
    for name in names:
        key = key_of(name)
        counts[key] = counts.get(key, 0) + 1
        keys.append((key, counts[key]))
    return keys


def apply_credits(categories, path=CREDITS_CACHE):
    """Attach cached performers and track names to entries by their provider
    links, so the site can be searched by singer or song title. Where the
    cache holds track ids, "trackIds" and "trackSource" (the provider they
    belong to) go along so the site can link a song directly; "trackIdsBy"
    adds the same songs' ids on the album's other provider, matched by
    song title."""
    if not path.exists():
        return
    cache = json.loads(path.read_text(encoding="utf-8"))
    by_url = cache.get("byUrl", {}) if isinstance(cache, dict) else {}
    for _subject, target in iter_link_targets(categories):
        links = target.get("links", {})
        source, credits = "spotify", by_url.get((links.get("spotify") or "").split("?")[0])
        if not credits:
            source, credits = "appleMusic", by_url.get(links.get("appleMusic", ""))
        if not isinstance(credits, dict):
            continue
        for key in ("artists", "tracks"):
            values = [value for value in credits.get(key, []) if isinstance(value, str) and value]
            if values:
                target[key] = values
        track_ids = credits.get("trackIds")
        if (
            isinstance(track_ids, list)
            and len(track_ids) == len(target.get("tracks", []))
            and len(track_ids) == len(credits.get("tracks", []))
            and any(track_ids)
        ):
            target["trackIds"] = track_ids
            target["trackSource"] = source
        track_artists = credits.get("trackArtists")
        if isinstance(track_artists, list) and len(track_artists) == len(target.get("tracks", [])) and any(track_artists):
            target["trackArtists"] = track_artists
        other_source = "appleMusic" if source == "spotify" else "spotify"
        other_url = links.get("appleMusic", "") if source == "spotify" else (links.get("spotify") or "").split("?")[0]
        other = by_url.get(other_url)
        if isinstance(other, dict) and "trackIds" in target:
            # Matched by title and by which of that title it is, so an album
            # with two "Laali Laali"s pairs the first with the first.
            ids = dict(zip(title_occurrences(other.get("tracks", [])), other.get("trackIds", [])))
            matched = [ids.get(key, "") for key in title_occurrences(target["tracks"])]
            if any(matched):
                target["trackIdsBy"] = {other_source: matched}


def youtube_song_key(title):
    """A song title without what providers add around it: '(From "Roja")',
    '- Remastered', 'feat. ...'. Shared with scripts/youtube_tracks.py."""
    text = re.sub(r"\s*[\(\[][^\)\]]*(from|feat|ft\.|version|remaster|original motion picture)[^\)\]]*[\)\]]", "", str(title or ""), flags=re.I)
    text = re.sub(r"\s+-\s+(from|remaster|feat).*$", "", text, flags=re.I)
    return normalize_search_text(text)


def apply_youtube_tracks(categories, path=YOUTUBE_TRACKS_CACHE):
    """Attach each song's YouTube video ("trackIdsBy": {"youtube": [...]}),
    found by scripts/youtube_tracks.py for the album's YouTube Music or
    YouTube link, matched to the album's songs by title. When every title
    but a few matches and both lists are the same length, the rest are
    matched by position. An album with no song list of its own takes
    YouTube's."""
    if not path.exists():
        return
    cache = json.loads(path.read_text(encoding="utf-8"))
    by_url = cache.get("byUrl", {}) if isinstance(cache, dict) else {}
    if not by_url:
        return
    for _subject, target in iter_link_targets(categories):
        links = target.get("links", {})
        record = by_url.get(links.get("youtubeMusic", "")) or by_url.get(links.get("youtube", ""))
        if not isinstance(record, dict) or not record.get("videoIds"):
            continue
        titles, ids = record.get("tracks", []), record.get("videoIds", [])
        if len(titles) != len(ids):
            continue
        ours = target.get("tracks") or []
        if not ours:
            target["tracks"] = list(titles)
            target.setdefault("trackIdsBy", {})["youtube"] = list(ids)
            continue
        # By title and by which of that title it is: the second "Laali
        # Laali" gets YouTube's second, not the first one again. Doubled
        # letters count once ("Mustafaa" is "Mustafa", "Vennilla" "Vennila").
        def key_of(name):
            return re.sub(r"(.)\1+", r"\1", youtube_song_key(name))
        by_title = dict(zip(title_occurrences(titles, key_of), ids))
        matched = [by_title.get(key, "") for key in title_occurrences(ours, key_of)]
        found = sum(1 for vid in matched if vid)
        # The rest by position, only when the two lists are in the same
        # order (every song that matched is at its own place); otherwise a
        # song would play another song's video.
        same_order = all(vid == ids[index] for index, vid in enumerate(matched) if vid) if len(ours) == len(ids) else False
        if same_order and found >= len(ours) / 2:
            matched = [vid or ids[index] for index, vid in enumerate(matched)]
        if any(matched):
            target.setdefault("trackIdsBy", {})["youtube"] = matched


def apply_directors(categories, path=WIKIPEDIA_SNAPSHOT):
    """Attach each film's director from the Wikipedia discography extract,
    so the site can be searched by director."""
    if not path.exists():
        return
    # Imported here: wikipedia_discography itself imports this module.
    import wikipedia_discography as wikipedia

    snapshot = json.loads(path.read_text(encoding="utf-8"))
    films = [
        entry
        for section in snapshot.get("sections", [])
        if section.get("kind") in {"film", "film-upcoming"}
        for entry in section.get("entries", [])
        if entry.get("director")
    ]
    if not films:
        return
    for category in categories:
        if category.get("id") != "films":
            continue
        for subsection in category.get("subsections", []):
            for item in subsection.get("items", []):
                titles = [version.get("title", "") for version in item.get("versions", [])] or [item.get("title", "")]
                year = item.get("year")
                for entry in films:
                    if year and entry.get("year") and abs(int(year) - int(entry["year"])) > 2:
                        continue
                    if any(
                        wikipedia.titles_match(name, title)
                        for name in wikipedia.entry_names(entry)
                        for title in titles if title
                    ):
                        item["director"] = entry["director"]
                        break


LYRICISTS_CACHE = CACHE_DIR / "lyricists.json"
COMPOSER_SINGER_NAME = "A. R. Rahman"
SONG_TITLE_MATCH_RATIO = 0.82


def song_title_key(title):
    """A song title reduced to how it sounds, so transliterations of the same
    title compare equal: "Chinna Chinna Aasai" and "Chinna Chinna Asai"."""
    text = re.sub(r"[(\[].*?[)\]]", " ", unicodedata.normalize("NFKD", title or "").lower())
    text = re.sub(r"\s+-\s+.*$", "", text)  # " - Bit", " - Reprise"
    text = re.sub(r"[^a-z0-9]+", "", text)
    for old, new in (("ph", "f"), ("w", "v"), ("z", "s"), ("ck", "k"), ("q", "k"), ("oo", "u"), ("ou", "u"),
                     ("ee", "i"), ("ie", "i"), ("ae", "e"), ("ai", "e"), ("ay", "e"), ("y", "i")):
        text = text.replace(old, new)
    text = re.sub(r"([bcdgjkpst])h", r"\1", text)
    return re.sub(r"(.)\1+", r"\1", text)


def song_titles_match(left, right):
    left, right = song_title_key(left), song_title_key(right)
    if not left or not right:
        return 0.0
    if left == right:
        return 1.0
    ratio = SequenceMatcher(None, left, right).ratio()
    return ratio if ratio >= SONG_TITLE_MATCH_RATIO else 0.0


def apply_lyricists(categories, path=LYRICISTS_CACHE, snapshot_path=WIKIPEDIA_SNAPSHOT):
    """Attach who wrote the lyrics to each film's albums.

    The names come from data/cache/lyricists.json (Wikipedia film and
    soundtrack articles, see scripts/wikipedia_lyricists.py), found through
    the article the Wikipedia discography extract gives for the film. A
    version gets the lyricists named for its language; names given without a
    language belong to the film's original language. Where the article says
    who wrote a particular song, "trackLyricists" lines up with "tracks".
    Returns how many albums were credited."""
    if not path.exists() or not snapshot_path.exists():
        return 0
    # Imported here: wikipedia_discography itself imports this module.
    import wikipedia_discography as wikipedia

    by_article = json.loads(path.read_text(encoding="utf-8")).get("byArticle", {})
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    films = []
    for section in snapshot.get("sections", []):
        if section.get("kind") not in {"film", "film-upcoming", "film-versions"}:
            continue
        for entry in section.get("entries", []):
            articles = [entry.get("article")] + [version.get("article") for version in entry.get("versions", [])]
            articles = [article for article in articles if article in by_article]
            if articles:
                films.append((entry, list(dict.fromkeys(articles))))
    credited = 0
    for category in categories:
        if category.get("id") != "films":
            continue
        for subsection in category.get("subsections", []):
            for item in subsection.get("items", []):
                versions = item.get("versions") or [item]
                titles = [version.get("title", "") for version in versions if version.get("title")]
                year = item.get("year")
                languages = {}
                songs = []
                original = ""
                for entry, articles in films:
                    if year and entry.get("year") and abs(int(year) - int(entry["year"])) > 2:
                        continue
                    if not any(wikipedia.titles_match(name, title) for name in wikipedia.entry_names(entry) for title in titles):
                        continue
                    original = original or entry.get("language", "")
                    for article in articles:
                        for language, names in by_article[article]["languages"].items():
                            bucket = languages.setdefault(language, [])
                            bucket.extend(name for name in names if name not in bucket)
                        songs.extend(by_article[article]["songs"])
                if not languages:
                    continue
                original = original or versions[0].get("language", "")
                for version in versions:
                    if is_languageless(version.get("title", "")):
                        continue  # no words, no lyricists
                    language = version.get("language", "")
                    is_original = language == original or len(versions) == 1 or language in ("", "Other")
                    names = list(languages.get(language, []))
                    if is_original:
                        names.extend(name for name in languages.get("", []) if name not in names)
                    if not names:
                        continue
                    version["lyricists"] = names
                    credited += 1
                    tracks = version.get("tracks") or []
                    by_track = [[] for _ in tracks]
                    for song in songs:
                        if song["language"] != language and not (is_original and not song["language"]):
                            continue
                        scores = [song_titles_match(song["title"], track) for track in tracks]
                        best = max(scores, default=0.0)
                        for index, score in enumerate(scores):
                            if best and score == best:
                                by_track[index] = [name for name in song["lyricists"]]
                    if any(by_track):
                        version["trackLyricists"] = by_track
    return credited


def apply_composer_vocals(categories, path=WIKIPEDIA_SNAPSHOT):
    """Credit A. R. Rahman as a singer on the songs he sings.

    Providers name him on nearly every track because he composed it, so the
    credits cache leaves him out of the singer lists altogether. The songs he
    actually sings come from the "As playback singer" table of the Wikipedia
    discography extract, matched to an album by film title, year and language
    and to a track by song title. Returns how many table rows found a song."""
    if not path.exists():
        return 0
    # Imported here: wikipedia_discography itself imports this module.
    import wikipedia_discography as wikipedia

    snapshot = json.loads(path.read_text(encoding="utf-8"))
    songs = [
        entry
        for section in snapshot.get("sections", [])
        if section.get("id") == "as-playback-singer"
        for entry in section.get("entries", [])
        if entry.get("title") and entry.get("work")
    ]
    matched = 0
    for entry in songs:
        found = False
        for category in categories:
            for subsection in category.get("subsections", []):
                for item in subsection.get("items", []):
                    versions = item.get("versions") or [item]
                    year = item.get("year")
                    if year and entry.get("year") and abs(int(year) - int(entry["year"])) > 2:
                        continue
                    if not any(
                        wikipedia.titles_match(entry["work"], version.get("title", ""))
                        for version in versions if version.get("title")
                    ):
                        continue
                    # The table names one language; a dub's own title for the
                    # song differs, so only that language's album is credited.
                    in_language = [version for version in versions if version.get("language") == entry.get("language")]
                    unlabelled = [version for version in versions if version.get("language") in (None, "", "Other")]
                    for version in in_language or unlabelled:
                        tracks = version.get("tracks") or []
                        scores = [song_titles_match(entry["title"], track) for track in tracks]
                        best = max(scores, default=0.0)
                        if not best:
                            continue
                        singers = version.setdefault("trackArtists", [[] for _ in tracks])
                        for index, score in enumerate(scores):
                            if score == best and COMPOSER_SINGER_NAME not in singers[index]:
                                singers[index] = [COMPOSER_SINGER_NAME] + list(singers[index])
                        artists = version.setdefault("artists", [])
                        if COMPOSER_SINGER_NAME not in artists:
                            artists.append(COMPOSER_SINGER_NAME)
                        found = True
        matched += found
    return matched


def provider_search_query(provider, subject):
    if provider == "web":
        parts = [
            '"A R Rahman"',
            f'"{subject["label"]}"',
            "official",
            "article",
        ]
        if subject.get("year"):
            parts.append(str(subject["year"]))
        return " ".join(parts)

    site = PROVIDER_SEARCH_SITES[provider]
    parts = [
        f"site:{site}",
        '"A R Rahman"',
        f'"{subject["label"]}"',
    ]
    language = subject.get("language")
    if language and language not in {"Other", "Version"}:
        parts.append(language)
    if subject.get("categoryId") == "films" and provider in {"spotify", "youtubeMusic", "appleMusic"}:
        parts.extend(['"Original Motion Picture Soundtrack"', "album"])
    if subject.get("year"):
        parts.append(str(subject["year"]))
    return " ".join(parts)


class GoogleCseResolver:
    def __init__(self, api_key=None, cse_id=None):
        self.api_key = api_key or os.environ.get("GOOGLE_API_KEY")
        self.cse_id = cse_id or os.environ.get("GOOGLE_CSE_ID")
        self.name = "Google Programmable Search"

    @property
    def available(self):
        return bool(self.api_key and self.cse_id)

    def search_items(self, query):
        params = urllib.parse.urlencode({
            "key": self.api_key,
            "cx": self.cse_id,
            "q": query,
            "num": 5,
        })
        request = urllib.request.Request(
            f"{GOOGLE_CSE_ENDPOINT}?{params}",
            headers={"User-Agent": "arrahman-discography-link-resolver/1.0"},
        )
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
        return payload.get("items", [])

    def resolve(self, provider, subject):
        query = provider_search_query(provider, subject)
        items = self.search_items(query)
        return pick_provider_link(provider, subject, items), query


def decode_duckduckgo_url(url):
    if not isinstance(url, str):
        return ""
    if url.startswith("//"):
        url = "https:" + url
    parsed = urllib.parse.urlparse(url)
    if (not parsed.netloc or parsed.netloc.endswith("duckduckgo.com")) and parsed.path.startswith("/l/"):
        target = urllib.parse.parse_qs(parsed.query).get("uddg", [""])[0]
        return target or url
    return url


class DuckDuckGoResultParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items = []
        self._current = None
        self._capture_title = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = set((attrs.get("class") or "").split())
        if tag == "a" and "result__a" in classes:
            self._current = {
                "link": decode_duckduckgo_url(attrs.get("href", "")),
                "title": "",
                "snippet": "",
            }
            self._capture_title = True

    def handle_data(self, data):
        if self._capture_title and self._current is not None:
            self._current["title"] += data

    def handle_endtag(self, tag):
        if tag == "a" and self._capture_title and self._current is not None:
            self._current["title"] = " ".join(self._current["title"].split())
            if self._current["link"] and self._current["title"]:
                self.items.append(self._current)
            self._current = None
            self._capture_title = False


def parse_duckduckgo_results(html):
    parser = DuckDuckGoResultParser()
    parser.feed(html or "")
    return parser.items


class DuckDuckGoResolver:
    name = "DuckDuckGo HTML search"
    available = True

    def search_items(self, query):
        params = urllib.parse.urlencode({"q": query})
        request = urllib.request.Request(
            f"{DUCKDUCKGO_HTML_ENDPOINT}?{params}",
            headers={
                "User-Agent": "Mozilla/5.0 arrahman-discography-link-resolver/1.0",
            },
        )
        with urllib.request.urlopen(request, timeout=8) as response:
            payload = response.read().decode("utf-8", errors="replace")
        return parse_duckduckgo_results(payload)

    def resolve(self, provider, subject):
        query = provider_search_query(provider, subject)
        items = self.search_items(query)
        return pick_provider_link(provider, subject, items), query


def create_search_resolver(search_engine="auto", google_api_key=None, google_cse_id=None):
    search_engine = (search_engine or "auto").lower()
    google = GoogleCseResolver(api_key=google_api_key, cse_id=google_cse_id)
    if search_engine == "google":
        return google
    if search_engine == "duckduckgo":
        return DuckDuckGoResolver()
    if google.available:
        return google
    return DuckDuckGoResolver()


def cache_provider_link(cache, subject, provider, url, query):
    key = subject_cache_key(subject)
    cached_subject = cache.setdefault("links", {}).setdefault(key, {
        "label": subject.get("label", ""),
        "language": subject.get("language", ""),
        "year": subject.get("year"),
        "providers": {},
    })
    cached_subject.setdefault("providers", {})[provider] = {
        "url": url,
        "query": query,
    }


def search_backend_unavailable_message(resolver, exc):
    if isinstance(exc, urllib.error.HTTPError) and exc.code in {403, 429}:
        return (
            f"Skipping provider link resolution: {resolver.name} returned HTTP {exc.code}. "
            "Build will use cached direct links and generated provider searches."
        )
    return ""


def resolve_missing_links(categories, cache, limit=50, provider_filter=None, search_engine="auto"):
    resolver = create_search_resolver(search_engine=search_engine)
    if not resolver.available:
        print("Skipping provider link resolution: selected search resolver is not available.", file=sys.stderr)
        return 0

    provider_filter = set(provider_filter or PROVIDERS)
    resolved = 0
    checked = 0
    failures = 0
    for subject, target in iter_link_targets(categories):
        links = target.get("links", {})
        for provider in subject["providers"]:
            if provider not in provider_filter or links.get(provider):
                continue
            if limit and checked >= limit:
                return resolved
            checked += 1
            try:
                url, query = resolver.resolve(provider, subject)
            except Exception as exc:
                backend_message = search_backend_unavailable_message(resolver, exc)
                if backend_message:
                    print(backend_message, file=sys.stderr)
                    return resolved
                print(f"WARNING: link resolution failed for {provider} {subject['label']}: {exc}", file=sys.stderr)
                failures += 1
                if failures >= 5:
                    print(f"Stopping provider link resolution after {failures} search failures.", file=sys.stderr)
                    return resolved
                continue
            if not url:
                continue
            failures = 0
            target.setdefault("links", {})[provider] = url
            links = target["links"]
            cache_provider_link(cache, subject, provider, url, query)
            resolved += 1
    return resolved


def find_source_category(source_dir, category_id):
    for path in sorted(Path(source_dir).glob("*.json")):
        category = json.loads(path.read_text(encoding="utf-8"))
        if category.get("id") == category_id:
            return path, category
    return None, None


def subject_target_in_item(item, subject):
    """The dict inside a source item that a link subject points at: one of
    a film's versions or singles, or the item itself."""
    for kind, key, index_key in (("filmVersion", "versions", "versionIndex"), ("filmSingle", "singles", "singleIndex")):
        if subject.get("type") == kind:
            index = int(subject.get(index_key) or 0) - 1
            rows = item.get(key, [])
            return rows[index] if 0 <= index < len(rows) else None
    return item


def source_target_matches(target, subject):
    if not isinstance(target, dict):
        return False
    if target.get("title") != subject.get("label"):
        return False
    language = subject.get("language")
    if language and target.get("language") != language:
        return False
    return True


def write_provider_link_to_source(source_dir, subject, provider, url):
    path, category = find_source_category(source_dir, subject.get("categoryId", ""))
    if not path or not category:
        return False

    subsection = next(
        (
            candidate
            for candidate in category.get("subsections", [])
            if candidate.get("id") == subject.get("subsectionId")
        ),
        None,
    )
    if not subsection:
        return False

    item_index = int(subject.get("entryIndex") or 0) - 1
    items = subsection.get("items", [])
    if item_index < 0 or item_index >= len(items):
        return False
    target = subject_target_in_item(items[item_index], subject)

    if not source_target_matches(target, subject):
        return False
    if target.get("links", {}).get(provider):
        return False

    target.setdefault("links", {})[provider] = url
    path.write_text(json.dumps(category, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return True


def normalize_spotify_resolution(value):
    if isinstance(value, SpotifyAlbumResolution):
        return value
    url, query = value
    return SpotifyAlbumResolution(url=url, query=query)


def resolve_missing_spotify_album_links(categories, cache, limit=0, resolver=None, source_dir=None):
    resolver = resolver or SpotifyAlbumResolver()
    if not resolver.available:
        print(
            "Skipping Spotify album resolution: SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET are required.",
            file=sys.stderr,
        )
        return 0

    targets = []
    for subject, target in iter_link_targets(categories):
        if subject.get("categoryId") != "films" or "spotify" not in subject.get("providers", []):
            continue
        if target.get("links", {}).get("spotify"):
            continue
        targets.append((subject, target))

    total_missing = len(targets)
    if limit:
        targets = targets[:limit]

    if not targets:
        print("Spotify album resolution: no missing film Spotify album links to check.", file=sys.stderr)
        return 0

    if limit and total_missing > len(targets):
        print(
            f"Spotify album resolution: checking {len(targets)} of {total_missing} missing film Spotify album links (limit {limit}).",
            file=sys.stderr,
        )
    else:
        print(
            f"Spotify album resolution: checking {len(targets)} missing film Spotify album links.",
            file=sys.stderr,
        )

    resolved = 0
    failures = 0
    for checked, (subject, target) in enumerate(targets, start=1):
        context = ", ".join(
            str(part)
            for part in (subject.get("language"), subject.get("versionYear") or subject.get("year"))
            if part
        )
        suffix = f" ({context})" if context else ""
        print(f"  [{checked}/{len(targets)}] {subject['label']}{suffix}", file=sys.stderr)
        try:
            result = normalize_spotify_resolution(resolver.resolve_album(subject))
        except urllib.error.HTTPError as exc:
            print(f"WARNING: Spotify album resolution failed for {subject['label']}: HTTP {exc.code}", file=sys.stderr)
            failures += 1
        except Exception as exc:
            print(f"WARNING: Spotify album resolution failed for {subject['label']}: {exc}", file=sys.stderr)
            failures += 1
        else:
            url = result.url
            if not url:
                detail = "no confident album match"
                if result.candidate_count:
                    detail += f"; {result.candidate_count} candidates"
                    if result.best_name:
                        detail += f"; best rejected: {result.best_name} (score {result.best_score})"
                    if result.best_url:
                        detail += f" {result.best_url}"
                print(f"      {detail}", file=sys.stderr)
                continue
            failures = 0
            target.setdefault("links", {})["spotify"] = url
            resolved += 1
            print(f"      resolved {url}", file=sys.stderr)
            if source_dir:
                if write_provider_link_to_source(source_dir, subject, "spotify", url):
                    print("      wrote source JSON", file=sys.stderr)
                else:
                    print("      source JSON not updated; entry already linked or not found", file=sys.stderr)
            continue

        if failures >= 5:
            print(f"Stopping Spotify album resolution after {failures} failures.", file=sys.stderr)
            return resolved
    print(f"Spotify album resolution: resolved {resolved} of {len(targets)} checked links.", file=sys.stderr)
    return resolved


def normalize_singles(item, item_providers):
    return [
        compact_empty({
            "title": single.get("title", ""),
            "language": single.get("language", ""),
            "date": single.get("date", ""),
            "links": normalize_links(single.get("links")),
            "linkOverrides": normalize_link_overrides(single.get("linkOverrides"), normalize_links(single.get("links"))),
            "sources": normalize_sources(single.get("sources")),
            "providers": normalize_providers(single.get("providers") or item_providers),
        })
        for single in item.get("singles", [])
    ]


def normalize_item(item, subsection_type, providers=None):
    if item.get("type") == "film" or subsection_type == "films":
        item_providers = normalize_providers(item.get("providers") or providers)
        versions = []
        for version in item.get("versions", []):
            links = normalize_links(version.get("links"))
            versions.append(compact_empty({
                "language": version.get("language", ""),
                "title": version.get("title", ""),
                "date": version.get("date", ""),
                "links": links,
                "linkOverrides": normalize_link_overrides(version.get("linkOverrides"), links),
                "sources": normalize_sources(version.get("sources")),
                "providers": normalize_providers(version.get("providers") or item_providers),
            }))

        singles = normalize_singles(item, item_providers)

        return compact_empty({
            "type": "film",
            "year": item.get("year"),
            "note": item.get("note", ""),
            "versions": versions,
            "singles": singles,
        })

    return compact_empty({
        "type": "work",
        "title": item.get("title", ""),
        "year": item.get("year"),
        "date": item.get("date", ""),
        "note": item.get("note", ""),
        "links": normalize_links(item.get("links")),
        "linkOverrides": normalize_link_overrides(item.get("linkOverrides"), normalize_links(item.get("links"))),
        "sources": normalize_sources(item.get("sources")),
        "providers": normalize_providers(item.get("providers") or providers),
        "singles": normalize_singles(item, item.get("providers") or providers),
    })


def load_source_categories():
    if not SOURCE_DIR.exists():
        print(f"ERROR: missing {SOURCE_DIR}", file=sys.stderr)
        sys.exit(1)

    categories = []
    for path in sorted(SOURCE_DIR.glob("*.json")):
        category = json.loads(path.read_text(encoding="utf-8"))
        category_providers = normalize_providers(category.get("providers"))
        normalized = {
            "id": category.get("id", ""),
            "num": category.get("num", ""),
            "title": category.get("title", ""),
            "subsections": [],
        }
        if category.get("blurb"):
            normalized["blurb"] = category["blurb"]
        for subsection in category.get("subsections", []):
            subsection_type = subsection.get("type", "list")
            providers = normalize_providers(subsection.get("providers") or category_providers)
            normalized["subsections"].append({
                "id": subsection.get("id", ""),
                "num": subsection.get("num", ""),
                "title": subsection.get("title", ""),
                "type": subsection_type,
                "providers": providers,
                "items": [
                    normalize_item(item, subsection_type, providers)
                    for item in subsection.get("items", [])
                ],
            })
        categories.append(normalized)

    if not categories:
        print(f"ERROR: no source JSON files found in {SOURCE_DIR}", file=sys.stderr)
        sys.exit(1)
    return categories


def quality_subjects(categories):
    for category in categories:
        for subsection in category.get("subsections", []):
            for index, item in enumerate(subsection.get("items", []), start=1):
                base = {
                    "categoryId": category["id"],
                    "category": category["title"],
                    "subsectionId": subsection["id"],
                    "subsection": subsection["title"],
                    "entryIndex": index,
                }
                if item.get("type") == "film":
                    for version_index, version in enumerate(item.get("versions", []), start=1):
                        yield {
                            **base,
                            "type": "filmVersion",
                            "versionIndex": version_index,
                            "label": version.get("title", ""),
                            "language": version.get("language", ""),
                            "year": item.get("year"),
                            "links": version.get("links", {}),
                            "sources": version.get("sources", []),
                            "providers": version.get("providers") or item.get("providers") or subsection.get("providers") or DEFAULT_PROVIDERS,
                        }
                else:
                    yield {
                        **base,
                        "type": "work",
                        "label": item.get("title", ""),
                        "year": item.get("year"),
                        "links": item.get("links", {}),
                        "sources": item.get("sources", []),
                        "providers": item.get("providers") or subsection.get("providers") or DEFAULT_PROVIDERS,
                    }
                for single_index, single in enumerate(item.get("singles", []), start=1):
                    yield {
                        **base,
                        "type": "filmSingle",
                        "singleIndex": single_index,
                        "label": single.get("title", ""),
                        "language": single.get("language", ""),
                        "year": extract_year(single.get("date", "")) or item.get("year"),
                        "links": single.get("links", {}),
                        "sources": single.get("sources", []),
                        "providers": single.get("providers") or item.get("providers") or subsection.get("providers") or DEFAULT_PROVIDERS,
                    }


def build_quality(categories):
    missing_links = []
    missing_sources = []
    for subject in quality_subjects(categories):
        missing = [provider for provider in subject["providers"] if not subject["links"].get(provider)]
        if missing and should_audit_missing_direct_links(subject):
            missing_links.append(compact_empty({
                "categoryId": subject["categoryId"],
                "category": subject["category"],
                "subsectionId": subject["subsectionId"],
                "subsection": subject["subsection"],
                "entryIndex": subject["entryIndex"],
                "versionIndex": subject.get("versionIndex"),
                "singleIndex": subject.get("singleIndex"),
                "type": subject["type"],
                "label": subject["label"],
                "language": subject.get("language", ""),
                "year": subject.get("year"),
                "missing": missing,
            }))
        if not subject["sources"]:
            missing_sources.append(compact_empty({
                "categoryId": subject["categoryId"],
                "category": subject["category"],
                "subsectionId": subject["subsectionId"],
                "subsection": subject["subsection"],
                "entryIndex": subject["entryIndex"],
                "versionIndex": subject.get("versionIndex"),
                "singleIndex": subject.get("singleIndex"),
                "type": subject["type"],
                "label": subject["label"],
                "language": subject.get("language", ""),
                "year": subject.get("year"),
            }))

    missing_links.sort(key=quality_gap_sort_key)
    missing_sources.sort(key=quality_gap_sort_key)

    return {
        "providers": PROVIDERS,
        "missingLinks": missing_links,
        "missingSources": missing_sources,
    }


def quality_gap_sort_key(item):
    year = item.get("year")
    if isinstance(year, int):
        sort_year = year
    elif isinstance(year, str) and year.isdigit():
        sort_year = int(year)
    else:
        sort_year = -1

    return (
        -sort_year,
        item.get("category", ""),
        item.get("subsection", ""),
        item.get("entryIndex") or 0,
        item.get("versionIndex") or 0,
        item.get("singleIndex") or 0,
        item.get("label", ""),
    )


def build_discography(
    link_cache_path=LINK_CACHE,
    resolve_links=False,
    resolve_limit=50,
    resolve_providers=None,
    search_engine="auto",
    resolve_spotify_albums=False,
    spotify_album_limit=0,
):
    categories = load_source_categories()
    cache = load_link_cache(Path(link_cache_path))
    cache_dirty = False
    if resolve_spotify_albums:
        resolved = resolve_missing_spotify_album_links(
            categories,
            cache,
            limit=spotify_album_limit,
            source_dir=SOURCE_DIR,
        )
        if resolved:
            print(f"✓ Resolved {resolved} Spotify album links into {SOURCE_DIR}")
    apply_cached_links(categories, cache)
    apply_artwork(categories)
    apply_credits(categories)
    apply_youtube_tracks(categories)
    apply_directors(categories)
    apply_composer_vocals(categories)
    apply_lyricists(categories)
    if resolve_links:
        resolved = resolve_missing_links(
            categories,
            cache,
            limit=resolve_limit,
            provider_filter=resolve_providers,
            search_engine=search_engine,
        )
        if resolved:
            cache_dirty = True
            print(f"✓ Resolved {resolved} provider links into {link_cache_path}")
    if cache_dirty:
        save_link_cache(cache, Path(link_cache_path))
    return {
        "schemaVersion": 2,
        "generatedFrom": "data/source/*.json",
        "generatedAt": datetime.now(timezone.utc).strftime("%d-%m-%Y"),
        "categories": categories,
        "quality": build_quality(categories),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "-o", "--output", default=str(DEFAULT_OUT),
        help="Output path for the bundled HTML"
    )
    parser.add_argument(
        "--link-cache", default=str(LINK_CACHE),
        help="Provider link cache read by every build and updated by --resolve-links"
    )
    parser.add_argument(
        "--resolve-links", action="store_true",
        help="Resolve missing direct provider links using the selected search backend"
    )
    parser.add_argument(
        "--resolve-spotify-albums", action="store_true",
        help="Resolve missing film Spotify links through Spotify album search using SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET"
    )
    parser.add_argument(
        "--spotify-album-limit", type=int, default=0,
        help="Maximum missing film Spotify album links to query; use 0 for no limit"
    )
    parser.add_argument(
        "--resolve-limit", type=int, default=50,
        help="Maximum missing provider links to query during --resolve-links; use 0 for no limit"
    )
    parser.add_argument(
        "--resolve-provider", choices=PROVIDERS, action="append",
        help="Limit --resolve-links to one provider; can be repeated"
    )
    parser.add_argument(
        "--search-engine", choices=["auto", "google", "duckduckgo"], default="auto",
        help="Search backend for --resolve-links. auto uses Google when GOOGLE_API_KEY and GOOGLE_CSE_ID exist, otherwise DuckDuckGo."
    )
    args = parser.parse_args()
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Read source files
    html = INDEX_HTML.read_text(encoding="utf-8")
    app_js = APP_JS.read_text(encoding="utf-8")
    data = build_discography(
        link_cache_path=Path(args.link_cache),
        resolve_links=args.resolve_links,
        resolve_limit=args.resolve_limit,
        resolve_providers=args.resolve_provider,
        search_engine=args.search_engine,
        resolve_spotify_albums=args.resolve_spotify_albums,
        spotify_album_limit=args.spotify_album_limit,
    )
    DATA_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    data_json = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")

    # Build replacement block
    bundled = (
        '<script id="discography-data" type="application/json">\n'
        + data_json
        + "\n</script>\n<script>\n"
        + app_js
        + "\n</script>"
    )

    # Find the script-tag block in index.html and replace it.
    # Use string operations (not regex) so we don't have to worry about backslash escaping.
    start_marker = "<!-- app logic; loads dist/discography.json -->"
    end_marker = '<script src="./app.js"></script>'
    start = html.find(start_marker)
    end = html.find(end_marker)
    if start == -1 or end == -1:
        print("ERROR: could not find script-tag block in index.html", file=sys.stderr)
        sys.exit(1)
    end += len(end_marker)

    bundled_html = html[:start] + bundled + html[end:]

    out_path.write_text(bundled_html, encoding="utf-8")
    size_kb = out_path.stat().st_size / 1024
    print(f"✓ Built {out_path} ({size_kb:.1f} KB)")


if __name__ == "__main__":
    main()
