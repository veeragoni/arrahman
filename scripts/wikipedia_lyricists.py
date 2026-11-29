#!/usr/bin/env python3
"""
Collect who wrote the lyrics of each film's songs from Wikipedia.

Music providers do not say who wrote a song's lyrics, so the archive reads it
from the film articles the Wikipedia discography extract already points at
(and the "... (soundtrack)" article a film links as its main article). Two
places are read:

- track listing templates: "all_lyrics", and "lyricsN" beside "titleN";
- sentences such as "lyrics written by ..." in the article text.

A dubbed version usually has its own lyricist, so names are kept per
language wherever the article says which version it is talking about.

The result is cached in data/cache/lyricists.json; scripts/build.py attaches
it to the entries. Run after scripts/wikipedia_discography.py.

Usage:
    python3 scripts/wikipedia_lyricists.py
    python3 scripts/wikipedia_lyricists.py --dry-run
"""

import argparse
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import build

WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "arrahman-discography-lyricists/1.0 (https://github.com/veeragoni/arrahman)"
SNAPSHOT_PATH = build.WIKIPEDIA_SNAPSHOT
LYRICISTS_PATH = build.CACHE_DIR / "lyricists.json"
BATCH_SIZE = 20
LANGUAGES = ["Tamil", "Telugu", "Hindi", "Malayalam", "Kannada", "Marathi", "English", "Urdu", "Bengali", "Punjabi"]
LANGUAGE_PATTERN = re.compile(r"\b(" + "|".join(LANGUAGES) + r")\b", re.IGNORECASE)
# Sections that mention lyricists for other reasons (awards won, reviews).
SKIPPED_SECTION_PATTERN = re.compile(
    r"accolade|award|reception|review|reference|external link|see also|notes|legacy|plot|cast|box office|release",
    re.IGNORECASE,
)
SOUNDTRACK_LINK_PATTERN = re.compile(r"\{\{\s*(?:main|main article|see also|further)\s*\|([^}]*)\}\}", re.IGNORECASE)
WIKILINK_PATTERN = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]")
NOT_A_NAME_PATTERN = re.compile(
    r"\d|\b(song|songs|lyrics|music|film|version|album|soundtrack|award|poem|poetry|traditional|folk|language|"
    r"sufi|qawwali|various|unknown|composer|director|singer|instrumental|theme|choir|chorus)\b",
    re.IGNORECASE,
)
# One person credited under a short and a full name.
NAME_ALIASES = {"Mehboob": "Mehboob Kotwal"}
COMPOSER_NAMES = {"a r rahman", "ar rahman", "rahman", "allah rakha rahman"}
PROSE_PATTERNS = [
    # "lyrics were written by X", "lyrics for the Tamil version were penned by X and Y"
    re.compile(
        r"lyrics?(?:\s+(?:for|of|to|in)\s+[^.;]{0,80}?)?\s+(?:(?:were|was|are|is|being)\s+)?(?:all\s+)?"
        r"(?:written|penned|authored|provided)\s+by\s+([^.;]+)",
        re.IGNORECASE,
    ),
    re.compile(r"\blyrics\s+by\s+([^.;]+)", re.IGNORECASE),
    # "X, Y and Z authored the lyrics", "X wrote the lyrics"
    re.compile(r"((?:\[\[[^\]]+\]\]|[A-Z][\w.]+(?: [A-Z][\w.]+){0,2})(?:(?:,| and|,? &)\s+(?:\[\[[^\]]+\]\]|[A-Z][\w.]+(?: [A-Z][\w.]+){0,2}))*)"
               r"\s+(?:authored|wrote|penned|written)\s+(?:all\s+)?(?:the\s+)?lyrics"),
]
# Where a list of names stops and something else begins.
NAME_LIST_END_PATTERN = re.compile(
    r",?\s+(?:except|while|whereas|with the exception|apart from|other than|who|which|that|for the|in the|on the|"
    r"based on|from the|and (?:the )?(?:music|score|soundtrack)|and was|and were|and is)\b",
    re.IGNORECASE,
)


def fetch_wikitext(titles, timeout=40):
    """{requested title: wikitext} for the articles that exist; redirects are followed."""
    results = {}
    titles = list(dict.fromkeys(title for title in titles if title))
    for start in range(0, len(titles), BATCH_SIZE):
        batch = titles[start:start + BATCH_SIZE]
        resolved = {title: title for title in batch}
        content = {}
        continuation = {}
        while True:
            params = urllib.parse.urlencode({
                "action": "query", "prop": "revisions", "rvprop": "content", "rvslots": "main",
                "redirects": 1, "format": "json", "formatversion": 2, "titles": "|".join(batch), **continuation,
            })
            request = urllib.request.Request(f"{WIKIPEDIA_API}?{params}", headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            query = payload.get("query", {})
            for step in ("normalized", "redirects"):
                mapping = {item["from"]: item["to"] for item in query.get(step, [])}
                resolved = {title: mapping.get(target, target) for title, target in resolved.items()}
            for page in query.get("pages", []):
                revisions = page.get("revisions") or []
                if revisions:
                    content[page.get("title", "")] = ((revisions[0].get("slots") or {}).get("main") or {}).get("content", "")
            continuation = payload.get("continue") or {}
            if not continuation:
                break
        for title, target in resolved.items():
            if content.get(target):
                results[title] = content[target]
    return results


def clean_name(text):
    """A person's name from a wikilink target or plain text, or ""."""
    name = re.sub(r"\s*\([^)]*\)\s*$", "", text or "")       # "Vaali (poet)" -> "Vaali"
    name = re.sub(r"<[^>]+>|\{\{[^}]*\}\}|'{2,}|\"", "", name)
    name = " ".join(name.replace("_", " ").split()).strip(" ,.;:-–")
    if len(name) < 3 or len(name) > 40 or len(name.split()) > 4 or not name[0].isupper():
        return ""
    if NOT_A_NAME_PATTERN.search(name):
        return ""
    if re.sub(r"[^a-z ]", " ", name.lower()).split() and " ".join(re.sub(r"[^a-z ]", " ", name.lower()).split()) in COMPOSER_NAMES:
        return ""
    return name


def names_from(text):
    """The people named in a credit: wikilinked names when there are any,
    otherwise the comma/and-separated plain names."""
    text = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", text or "", flags=re.DOTALL)
    stop = NAME_LIST_END_PATTERN.search(text)
    head = text[:stop.start()] if stop else text
    names = []
    links = WIKILINK_PATTERN.findall(head)
    if links:
        candidates = [target for target, _label in links]
    else:
        candidates = re.split(r"\s*(?:,|&|\band\b|/|<br\s*/?>)\s*", re.sub(r"\{\{[^}]*\}\}", "", head))
    for candidate in candidates:
        name = clean_name(candidate)
        if name and name not in names:
            names.append(name)
    return names


def language_in(text):
    match = LANGUAGE_PATTERN.search(text or "")
    return match.group(1).title() if match else ""


def template_blocks(text, name):
    """(start offset, body) of every {{name ...}} template, braces balanced."""
    blocks = []
    for match in re.finditer(r"\{\{\s*" + name + r"\b", text, re.IGNORECASE):
        depth, index = 0, match.start()
        while index < len(text) - 1:
            pair = text[index:index + 2]
            if pair == "{{":
                depth += 1
                index += 2
            elif pair == "}}":
                depth -= 1
                index += 2
                if depth == 0:
                    blocks.append((match.start(), text[match.end():index - 2]))
                    break
            else:
                index += 1
    return blocks


def template_params(body):
    """{name: value} of a template's named parameters."""
    params = {}
    # Split on top-level pipes only: pipes inside [[links]] and {{templates}} stay.
    depth, start, parts = 0, 0, []
    index = 0
    while index < len(body):
        pair = body[index:index + 2]
        if pair in ("[[", "{{"):
            depth += 1
            index += 2
        elif pair in ("]]", "}}"):
            depth -= 1
            index += 2
        else:
            if body[index] == "|" and depth == 0:
                parts.append(body[start:index])
                start = index + 1
            index += 1
    parts.append(body[start:])
    for part in parts:
        if "=" in part:
            key, value = part.split("=", 1)
            params[key.strip().lower()] = value.strip()
    return params


def heading_before(text, offset):
    """The nearest heading or bold line above an offset: where a track listing
    says which language version it is."""
    window = text[max(0, offset - 400):offset]
    lines = [line.strip() for line in window.splitlines() if line.strip()]
    for line in reversed(lines):
        if line.startswith("=") or line.startswith("'''") or line.startswith(";"):
            return line
    return ""


def parse_track_listings(text):
    """[{language, lyricists, songs: [{title, lyricists}]}] from the track
    listing templates of an article."""
    listings = []
    for offset, body in template_blocks(text, r"track\s*list(?:ing)?"):
        params = template_params(body)
        language = language_in(params.get("headline", "")) or language_in(heading_before(text, offset))
        everyone = names_from(params.get("all_lyrics", ""))
        songs = []
        for key, value in params.items():
            match = re.fullmatch(r"lyrics(\d+)", key)
            if not match:
                continue
            names = names_from(value)
            title = re.sub(r"<[^>]+>|'{2,}", "", params.get("title" + match.group(1), ""))
            title = WIKILINK_PATTERN.sub(lambda link: link.group(2) or link.group(1), title).strip(' "')
            if names and title:
                songs.append({"title": title, "lyricists": names})
        if everyone or songs:
            listings.append({"language": language, "lyricists": everyone, "songs": songs})
    return listings


def relevant_text(text):
    """An article without the sections that name lyricists for other reasons."""
    kept = []
    skipping = False
    for chunk in re.split(r"(?m)^(==+[^=\n]+==+)\s*$", text):
        if re.fullmatch(r"==+[^=\n]+==+", chunk):
            # A subsection of a skipped section stays skipped; a new top-level one decides again.
            if chunk.startswith("==") and not chunk.startswith("==="):
                skipping = bool(SKIPPED_SECTION_PATTERN.search(chunk))
            continue
        if not skipping:
            kept.append(chunk)
    return "\n".join(kept)


def parse_prose(text):
    """[{language, lyricists}] from sentences about who wrote the lyrics."""
    found = []
    body = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", relevant_text(text), flags=re.DOTALL)
    body = re.sub(r"\{\{(?:sfn|efn|cite)[^}]*\}\}", "", body, flags=re.IGNORECASE)
    for sentence in re.split(r"(?<=[.;])\s+|\n", body):
        if "lyric" not in sentence.lower() or sentence.lstrip().startswith(("|", "!", "{")):
            continue
        for pattern in PROSE_PATTERNS:
            match = pattern.search(sentence)
            if not match:
                continue
            names = names_from(match.group(1))
            if names:
                # "The lyrics for the Tamil version were written by ..."
                found.append({"language": language_in(sentence[:match.start(1)]), "lyricists": names})
            break
    return found


def extract_lyricists(texts):
    """{"languages": {language or "": [names]}, "songs": [...], "loose":
    {language: [names]}} from the wikitext of a film's article and its
    soundtrack article. "loose" holds names read from sentences rather than
    track listings; collect() keeps only the ones it can trust."""
    languages = {}
    loose = {}
    songs = []

    def add(bucket_by_language, language, names):
        bucket = bucket_by_language.setdefault(language, [])
        for name in names:
            if name not in bucket:
                bucket.append(name)

    for text in texts:
        for listing in parse_track_listings(text):
            add(languages, listing["language"], listing["lyricists"])
            for song in listing["songs"]:
                add(languages, listing["language"], song["lyricists"])
                songs.append({"title": song["title"], "language": listing["language"], "lyricists": song["lyricists"]})
        for credit in parse_prose(text):
            add(loose, credit["language"], credit["lyricists"])
    return {"languages": languages, "songs": songs, "loose": loose}


def name_key(name):
    """One key for the spellings of a name: "Anantha Sriram", "Ananta Sreeram"."""
    return build.song_title_key(name)


def settle_names(by_article):
    """Keep only names that can be trusted, each under one spelling.

    A name from a track listing is trusted. A name read from a sentence is
    kept only if a track listing somewhere names the same person, or several
    films' sentences do: that drops the actors and places a loose sentence
    pattern picks up."""
    trusted = set()
    loose_counts = {}
    spellings = {}

    def note(name):
        counts = spellings.setdefault(name_key(name), {})
        counts[name] = counts.get(name, 0) + 1

    for credits in by_article.values():
        for names in credits["languages"].values():
            for name in names:
                trusted.add(name_key(name))
                note(name)
        seen = set()
        for names in credits["loose"].values():
            for name in names:
                note(name)
                seen.add(name_key(name))
        for key in seen:
            loose_counts[key] = loose_counts.get(key, 0) + 1
    trusted |= {key for key, count in loose_counts.items() if count >= 3}
    # The longest of the commonest spellings: "Mehboob Kotwal" over "Mehboob".
    canonical = {key: max(counts, key=lambda name: (counts[name], len(name))) for key, counts in spellings.items()}
    for short, full in NAME_ALIASES.items():
        if name_key(full) in canonical:
            canonical[name_key(short)] = canonical[name_key(full)]
            if name_key(short) in trusted:
                trusted.add(name_key(full))

    settled = {}
    for article, credits in by_article.items():
        languages = {}
        for source in (credits["languages"], credits["loose"]):
            for language, names in source.items():
                # A sentence only fills in a language no track listing covers.
                if source is credits["loose"] and credits["languages"].get(language):
                    continue
                for name in names:
                    key = name_key(name)
                    if key in trusted and canonical[key] not in languages.setdefault(language, []):
                        languages[language].append(canonical[key])
        languages = {language: names for language, names in languages.items() if names}
        songs = [
            {**song, "lyricists": [canonical[name_key(name)] for name in song["lyricists"]]}
            for song in credits["songs"]
        ]
        if languages:
            settled[article] = {"languages": languages, "songs": songs}
    return settled


def film_articles(snapshot):
    """Every film article the discography extract names."""
    articles = []
    for section in snapshot.get("sections", []):
        for entry in section.get("entries", []):
            if entry.get("article"):
                articles.append(entry["article"])
            for version in entry.get("versions", []):
                if version.get("article"):
                    articles.append(version["article"])
    return list(dict.fromkeys(articles))


def soundtrack_article(text):
    """The article a film names as the main article of its music."""
    for match in SOUNDTRACK_LINK_PATTERN.finditer(text):
        for target in match.group(1).split("|"):
            target = target.strip()
            if re.search(r"soundtrack|\(album\)|\(score\)", target, re.IGNORECASE) and "=" not in target:
                return target.replace(" ", "_")
    return ""


def collect(snapshot, fetch=fetch_wikitext):
    articles = film_articles(snapshot)
    texts = fetch([article.replace("_", " ") for article in articles])
    texts = {article: texts.get(article.replace("_", " "), "") for article in articles}
    soundtracks = {article: soundtrack_article(text) for article, text in texts.items() if text}
    wanted = sorted({target for target in soundtracks.values() if target})
    soundtrack_texts = fetch([target.replace("_", " ") for target in wanted])
    by_article = {}
    for article, text in texts.items():
        if not text:
            continue
        extra = soundtrack_texts.get(soundtracks.get(article, "").replace("_", " "), "")
        # The soundtrack article is the fuller source, so it is read first.
        credits = extract_lyricists([source for source in (extra, text) if source])
        if credits["languages"] or credits["loose"]:
            by_article[article] = credits
    return settle_names(by_article)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="Report what was found without writing the cache")
    args = parser.parse_args()
    if not SNAPSHOT_PATH.exists():
        print("ERROR: run scripts/wikipedia_discography.py first.", file=sys.stderr)
        return 1
    snapshot = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    by_article = collect(snapshot)
    people = {name for credits in by_article.values() for names in credits["languages"].values() for name in names}
    print(f"Lyricists: {len(by_article)} film articles name {len(people)} lyricists.", file=sys.stderr)
    if not args.dry_run:
        payload = {"schemaVersion": 1, "source": "https://en.wikipedia.org/", "byArticle": by_article}
        LYRICISTS_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
