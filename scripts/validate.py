#!/usr/bin/env python3
"""Validate the static site wiring before publishing."""

from __future__ import annotations

import json
import re
from pathlib import Path

import build  # scripts/ is on the path when this file runs


ROOT = Path(__file__).resolve().parent.parent
DATA_JSON = ROOT / "dist" / "discography.json"
SOURCE_DIR = ROOT / "data" / "source"
CACHE_DIR = ROOT / "data" / "cache"
LINK_CACHE = CACHE_DIR / "provider-links.json"
WIKIPEDIA_SNAPSHOT = CACHE_DIR / "wikipedia-discography.json"
CREDITS_CACHE = CACHE_DIR / "credits.json"
INDEX_HTML = ROOT / "index.html"
DIST_HTML = ROOT / "dist" / "arrahman-discography.html"
WORKFLOW = ROOT / ".github" / "workflows" / "pages.yml"
PROVIDERS = {"spotify", "youtubeMusic", "appleMusic", "youtube", "web"}
ANALYTICS_MEASUREMENT_ID = "G-BCFG606ELC"
OLD_ANALYTICS_MEASUREMENT_IDS = {"G-6VD8ZYDD5J"}
PROVIDER_URL_PATTERNS = {
    "spotify": re.compile(r"^https://open\.spotify\.com/(album|track|playlist)/"),
    "youtubeMusic": re.compile(r"^https://music\.youtube\.com/(watch|playlist|browse)"),
    "appleMusic": re.compile(r"^https://music\.apple\.com/"),
    "youtube": re.compile(r"^https://(www\.)?(youtube\.com/(watch|playlist)|youtu\.be/)"),
    "web": re.compile(r"^https?://"),
}
FILM_SOUNDTRACK_URL_PATTERNS = {
    "spotify": re.compile(r"^https://open\.spotify\.com/album/"),
    # YouTube Music often has a film's soundtrack only as a jukebox video,
    # so a watch link is accepted there as well as an album or playlist.
    "youtubeMusic": re.compile(r"^https://music\.youtube\.com/(watch|playlist|browse)"),
    "appleMusic": re.compile(r"^https://music\.apple\.com/.*/album/"),
}
NONCREATIVE_PROVIDER_EXCEPTIONS = {
    "guest-docs": ["youtube"],
    "guest-films": ["youtube"],
}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"ERROR: {message}")


def require_analytics_notice(html: str, path: str) -> None:
    require(f"https://www.googletagmanager.com/gtag/js?id={ANALYTICS_MEASUREMENT_ID}" in html, f"{path} must load the configured Google Analytics tag")
    require(f"gtag('config', '{ANALYTICS_MEASUREMENT_ID}')" in html, f"{path} must configure Google Analytics with {ANALYTICS_MEASUREMENT_ID}")
    for old_id in OLD_ANALYTICS_MEASUREMENT_IDS:
        require(old_id not in html, f"{path} must not reference old Google Analytics measurement ID {old_id}")
    require('id="analytics-notice"' in html, f"{path} must include an analytics notice banner")
    require('class="analytics-notice"' in html, f"{path} analytics notice must use the analytics-notice class")
    require('id="analytics-notice-close"' in html, f"{path} analytics notice must include a dismiss control")
    require("Google Analytics" in html, f"{path} analytics notice must name Google Analytics")
    notice_match = re.search(r'<aside[^>]+id="analytics-notice"[\s\S]*?</aside>', html)
    require(notice_match is not None, f"{path} analytics notice must be an aside")
    notice_text = notice_match.group(0).lower()
    require("accept" not in notice_text, f"{path} analytics notice must not include accept language")
    require("deny" not in notice_text, f"{path} analytics notice must not include deny language")
    require("gtag('consent" not in html, f"{path} must not gate analytics behind consent mode")


def count_entries(category: dict) -> int:
    return sum(len(subsection.get("items", [])) for subsection in category.get("subsections", []))


def provider_url_pattern(provider: str, category_id: str = "") -> re.Pattern[str]:
    return FILM_SOUNDTRACK_URL_PATTERNS.get(provider) if category_id == "films" and provider in FILM_SOUNDTRACK_URL_PATTERNS else PROVIDER_URL_PATTERNS[provider]


def expected_noncreative_providers(subsection_id: str) -> list[str]:
    return NONCREATIVE_PROVIDER_EXCEPTIONS.get(subsection_id, ["web", "youtube"])


def validate_links(value: object, path: str, category_id: str = "", overrides: object = None) -> None:
    """``overrides`` lists providers a maintainer vouched for on this row
    (its "linkOverrides"): any link of that provider is accepted there."""
    require(isinstance(value, dict), f"{path} links must be an object")
    unknown = set(value) - PROVIDERS
    require(not unknown, f"{path} has unknown providers: {', '.join(sorted(unknown))}")
    overrides = overrides or []
    require(isinstance(overrides, list), f"{path}.linkOverrides must be a list")
    for provider in overrides:
        require(provider in value, f"{path}.linkOverrides names {provider}, which has no link")
    for provider, url in value.items():
        require(isinstance(url, str), f"{path}.{provider} must be a string")
        pattern = PROVIDER_URL_PATTERNS[provider] if provider in overrides else provider_url_pattern(provider, category_id)
        require(pattern.search(url), f"{path}.{provider} must be a direct {provider} URL")


def validate_providers(value: object, path: str) -> list[str] | None:
    if value is None:
        return None
    require(isinstance(value, list), f"{path} providers must be a list")
    require(value, f"{path} providers must not be empty")
    unknown = set(value) - PROVIDERS
    require(not unknown, f"{path} has unknown providers: {', '.join(sorted(unknown))}")
    return value


def validate_link_cache() -> None:
    if not LINK_CACHE.exists():
        return
    cache = json.loads(LINK_CACHE.read_text(encoding="utf-8"))
    require(cache.get("schemaVersion") == 1, "provider-links.json must use schemaVersion 1")
    links = cache.get("links")
    require(isinstance(links, dict), "provider-links.json links must be an object")
    for key, subject in links.items():
        require(isinstance(subject, dict), f"provider-links.json {key} must be an object")
        providers = subject.get("providers")
        require(isinstance(providers, dict), f"provider-links.json {key}.providers must be an object")
        unknown = set(providers) - PROVIDERS
        require(not unknown, f"provider-links.json {key} has unknown providers: {', '.join(sorted(unknown))}")
        for provider, record in providers.items():
            require(isinstance(record, dict), f"provider-links.json {key}.{provider} must be an object")
            url = record.get("url")
            require(isinstance(url, str), f"provider-links.json {key}.{provider}.url must be a string")
            category_id = key.split("|", 1)[0]
            require(provider_url_pattern(provider, category_id).search(url), f"provider-links.json {key}.{provider}.url must be a direct provider URL")


def validate_wikipedia_snapshot() -> None:
    if not WIKIPEDIA_SNAPSHOT.exists():
        return
    snapshot = json.loads(WIKIPEDIA_SNAPSHOT.read_text(encoding="utf-8"))
    require(snapshot.get("schemaVersion") == 1, "wikipedia-discography.json must use schemaVersion 1")
    sections = snapshot.get("sections")
    require(isinstance(sections, list) and sections, "wikipedia-discography.json must contain sections")
    require(
        any(section.get("kind") == "film" for section in sections),
        "wikipedia-discography.json must contain film score sections",
    )
    for section in sections:
        require(section.get("id"), "wikipedia-discography.json sections must have ids")
        require(isinstance(section.get("entries"), list), f"wikipedia section {section.get('id')} must list entries")
        for entry in section["entries"]:
            require(entry.get("title"), f"wikipedia section {section['id']} has an entry without a title")


def validate_lyricists_cache() -> None:
    path = CACHE_DIR / "lyricists.json"
    if not path.exists():
        return
    by_article = json.loads(path.read_text(encoding="utf-8")).get("byArticle")
    require(isinstance(by_article, dict), "lyricists.json must contain a byArticle object")
    for article, credits in by_article.items():
        languages = credits.get("languages")
        require(
            isinstance(languages, dict)
            and all(isinstance(names, list) and all(isinstance(name, str) and name for name in names) for names in languages.values()),
            f"lyricists.json {article} must list lyricist names per language",
        )
        for song in credits.get("songs", []):
            require(
                isinstance(song.get("title"), str) and isinstance(song.get("lyricists"), list),
                f"lyricists.json {article} songs need a title and lyricists",
            )


def validate_credits_cache() -> None:
    if not CREDITS_CACHE.exists():
        return
    cache = json.loads(CREDITS_CACHE.read_text(encoding="utf-8"))
    by_url = cache.get("byUrl")
    require(isinstance(by_url, dict), "credits.json must contain a byUrl object")
    for url, credits in by_url.items():
        require(url.startswith("https://"), f"credits.json key must be a provider URL: {url}")
        for key in ("artists", "tracks"):
            values = credits.get(key)
            require(
                isinstance(values, list) and all(isinstance(value, str) for value in values),
                f"credits.json {url} must list {key} as strings",
            )
        track_ids = credits.get("trackIds")
        if track_ids is not None:
            require(
                isinstance(track_ids, list)
                and all(isinstance(value, str) for value in track_ids)
                and len(track_ids) == len(credits["tracks"]),
                f"credits.json {url} must list one trackIds string per track",
            )
        track_artists = credits.get("trackArtists")
        if track_artists is not None:
            require(
                isinstance(track_artists, list)
                and len(track_artists) == len(credits["tracks"])
                and all(isinstance(names, list) and all(isinstance(name, str) for name in names) for names in track_artists),
                f"credits.json {url} must list the trackArtists of each track",
            )


def validate_suggestion_form() -> None:
    """The site's suggest buttons pre-fill the issue form by field id, and
    scripts/apply_link_issue.py reads the answers back by field label. Both
    break silently if the form is renamed, so check they still line up."""
    form_path = ROOT / ".github" / "ISSUE_TEMPLATE" / "add-link.yml"
    require(form_path.exists(), "missing .github/ISSUE_TEMPLATE/add-link.yml")
    form = form_path.read_text(encoding="utf-8")
    app_js = (ROOT / "app.js").read_text(encoding="utf-8")
    require("template: 'add-link.yml'" in app_js, "app.js must open the add-link.yml issue form")
    prefilled = ("entry", "language", "section")
    editable = ("release-date", "spotify", "apple-music", "youtube-music", "youtube")
    start = app_js.index("function suggestLinkUrl")
    builder = app_js[start:app_js.index("\n  }\n", start)]
    for field_id in prefilled + editable:
        require(re.search(rf"^\s+id: {field_id}$", form, re.MULTILINE), f"add-link.yml must keep the field id {field_id}")
        require(f"'{field_id}'" in app_js or f" {field_id}:" in app_js, f"app.js must know the form field {field_id}")
    for field_id in prefilled:
        require(re.search(rf"\b{field_id}:", builder), f"app.js must pre-fill the {field_id} field")
    # The form is only ever sent what the visitor typed in the site's
    # suggest sheet. Sending an album's existing links would invite edits
    # on GitHub's form, and GitHub submits a pre-filled value instead of an
    # edit typed over it — the correction is silently lost.
    require("item.links" not in builder and "item.date" not in builder,
            "app.js must not pre-fill the issue form with an album's existing links or date")
    html = INDEX_HTML.read_text(encoding="utf-8")
    for element_id in ("suggest-sheet", "suggest-fields", "suggest-paste", "suggest-date", "suggest-source", "suggest-go"):
        require(f'id="{element_id}"' in html, f"index.html must include the suggest sheet element #{element_id}")
    for label in ("Entry", "Language", "Section", "Release date", "Spotify link", "Apple Music link",
                  "YouTube Music link", "YouTube link", "Source or notes"):
        require(f"label: {label}\n" in form, f"add-link.yml must keep the field label {label!r}")
    require((ROOT / ".github" / "workflows" / "apply-suggestion.yml").exists(), "missing apply-suggestion workflow")


def validate_pwa(html: str) -> None:
    """The site must stay installable: manifest, icons, and a service worker
    that precaches files which actually exist."""
    require('<link rel="manifest" href="./manifest.webmanifest" />' in html, "index.html must link the web app manifest")
    require('rel="apple-touch-icon"' in html, "index.html must declare an apple-touch-icon")
    manifest_path = ROOT / "manifest.webmanifest"
    require(manifest_path.exists(), "missing manifest.webmanifest")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for key in ("name", "short_name", "start_url", "display", "icons"):
        require(manifest.get(key), f"manifest.webmanifest must set {key}")
    sizes = set()
    for icon in manifest["icons"]:
        require((ROOT / icon["src"]).exists(), f"manifest icon {icon['src']} is missing")
        sizes.add(icon.get("sizes"))
    require({"192x192", "512x512"} <= sizes, "manifest.webmanifest needs 192x192 and 512x512 icons")
    require(any("maskable" in icon.get("purpose", "") for icon in manifest["icons"]), "manifest.webmanifest needs a maskable icon")

    worker_path = ROOT / "sw.js"
    require(worker_path.exists(), "missing sw.js")
    worker = worker_path.read_text(encoding="utf-8")
    require("register('./sw.js')" in (ROOT / "app.js").read_text(encoding="utf-8"), "app.js must register sw.js")
    precache = re.search(r"const PRECACHE = \[(.*?)\];", worker, re.DOTALL)
    require(precache is not None, "sw.js must declare a PRECACHE list")
    for url in re.findall(r"'([^']+)'", precache.group(1)):
        target = ROOT / ("index.html" if url == "./" else url)
        require(target.exists(), f"sw.js precaches {url}, which does not exist")


def validate_explore_page() -> None:
    """The graph page reads the same generated data as the archive."""
    page = ROOT / "explore.html"
    script = ROOT / "explore.js"
    require(page.exists() and script.exists(), "missing explore.html or explore.js")
    html = page.read_text(encoding="utf-8")
    require_analytics_notice(html, "explore.html")
    require('<script src="./explore.js"></script>' in html, "explore.html must load explore.js")
    require('href="./explore.html"' in INDEX_HTML.read_text(encoding="utf-8"), "index.html must link the explore page")
    code = script.read_text(encoding="utf-8")
    require("'./dist/discography.json'" in code, "explore.js must read dist/discography.json")
    for name, value in re.findall(r"--c-(\w+): (#[0-9a-f]{6});", html):
        rgb = ", ".join(str(int(value[i:i + 2], 16)) for i in (1, 3, 5))
        require(f"{name}: '{rgb}'" in code, f"explore.js and explore.html must agree on the {name} colour")


def find_provider_link(categories: list[dict], title: str, provider: str) -> str:
    for category in categories:
        for subsection in category.get("subsections", []):
            for item in subsection.get("items", []):
                if item.get("type") == "film":
                    for version in item.get("versions", []):
                        if version.get("title") == title:
                            return version.get("links", {}).get(provider, "")
                elif item.get("title") == title:
                    return item.get("links", {}).get(provider, "")
    return ""


def validate_source_category(category: dict, source_name: str) -> None:
    required_category_keys = {"id", "num", "title", "subsections"}
    required_subsection_keys = {"id", "num", "title", "type", "items"}
    require(required_category_keys <= category.keys(), f"{source_name}: category is missing keys")
    category_providers = validate_providers(category.get("providers"), f"{source_name}:{category['id']}")
    if category["id"] == "ads":
        require(category_providers == ["youtube"], "Advertisements & Ringtones must use the YouTube provider")
    if category["id"] == "noncreative":
        require(category_providers == ["web", "youtube"], "Other Work, Institutions & Curation must use the Web and YouTube providers")
    require(isinstance(category["subsections"], list), f"{source_name}: subsections must be a list")
    require(count_entries(category) > 0, f"{source_name}: category must contain entries")
    for subsection in category["subsections"]:
        require(required_subsection_keys <= subsection.keys(), f"{source_name}: subsection is missing keys")
        require(subsection["type"] in {"films", "list"}, f"{source_name}: unknown subsection type {subsection['type']}")
        providers = validate_providers(subsection.get("providers"), f"{source_name}:{subsection['id']}")
        effective_providers = providers or category_providers
        if category["id"] == "ads":
            require(effective_providers == ["youtube"], "Advertisements & Ringtones subsections must use the YouTube provider")
        if category["id"] == "noncreative":
            expected_providers = expected_noncreative_providers(subsection["id"])
            require(
                effective_providers == expected_providers,
                f"Other Work, Institutions & Curation subsection {subsection['id']} must use providers {expected_providers}",
            )
        if subsection["id"] == "videos-film":
            require(providers == ["youtube"], "Video of Film Songs must use the YouTube provider")
        require(isinstance(subsection["items"], list), f"{source_name}: {subsection['id']} items must be a list")
        for idx, item in enumerate(subsection["items"], start=1):
            item_path = f"{source_name}:{subsection['id']}[{idx}]"
            require("y" not in item, f"{item_path} must use year, not y")
            require(item.get("type") in {"film", "work"}, f"{item_path} must declare type film or work")
            item_providers = validate_providers(item.get("providers"), f"{item_path}.providers")
            effective_item_providers = item_providers or effective_providers
            if category["id"] == "ads":
                require(effective_item_providers == ["youtube"], "Advertisements & Ringtones entries must use the YouTube provider")
            if category["id"] == "noncreative":
                expected_providers = expected_noncreative_providers(subsection["id"])
                require(
                    effective_item_providers == expected_providers,
                    f"Other Work, Institutions & Curation entries in {subsection['id']} must use providers {expected_providers}",
                )
            if item["type"] == "film":
                require("year" in item, f"{item_path} film must have year")
                require(isinstance(item.get("versions"), list) and item["versions"], f"{item_path} film must have versions")
                require("links" not in item, f"{item_path} film links belong on versions")
                languageless_titles = set()
                for version_idx, version in enumerate(item["versions"], start=1):
                    version_path = f"{item_path}.versions[{version_idx}]"
                    if build.is_languageless(version.get("title", "")):
                        # One score / instrumental row per film, without a language.
                        require(not version.get("language"), f"{version_path} is a score or instrumental album and has no language")
                        kind = build.version_kind(version.get("title", ""))
                        require(kind not in languageless_titles, f"{version_path} repeats the film's {kind} row")
                        languageless_titles.add(kind)
                    else:
                        require(version.get("language"), f"{version_path} must have language")
                    require(version.get("title"), f"{version_path} must have title")
                    version_providers = validate_providers(version.get("providers"), f"{version_path}.providers")
                    if category["id"] == "ads":
                        require((version_providers or effective_item_providers) == ["youtube"], "Advertisements & Ringtones versions must use the YouTube provider")
                    validate_links(version.get("links", {}), version_path, category["id"], version.get("linkOverrides"))
                    require(isinstance(version.get("sources", []), list), f"{version_path}.sources must be a list")
                singles = item.get("singles", [])
                require(isinstance(singles, list), f"{item_path}.singles must be a list")
                seen_singles = set()
                for single_idx, single in enumerate(singles, start=1):
                    single_path = f"{item_path}.singles[{single_idx}]"
                    require(isinstance(single, dict), f"{single_path} must be an object")
                    require(single.get("title"), f"{single_path} must have title")
                    require(single.get("links"), f"{single_path} must have at least one link")
                    validate_providers(single.get("providers"), f"{single_path}.providers")
                    validate_links(single.get("links", {}), single_path, category["id"], single.get("linkOverrides"))
                    require(isinstance(single.get("sources", []), list), f"{single_path}.sources must be a list")
                    key = ((single.get("links") or {}).get("spotify") or (single.get("links") or {}).get("appleMusic") or "").split("?")[0]
                    require(key not in seen_singles, f"{single_path} repeats another single's link")
                    seen_singles.add(key)
            else:
                require("singles" not in item, f"{item_path} only films carry singles")
                require(item.get("title"), f"{item_path} work must have title")
                validate_links(item.get("links", {}), item_path, category["id"], item.get("linkOverrides"))
                require(isinstance(item.get("sources", []), list), f"{item_path}.sources must be a list")


def main() -> None:
    require(SOURCE_DIR.exists(), "missing data/source")
    validate_link_cache()
    validate_wikipedia_snapshot()
    validate_credits_cache()
    validate_lyricists_cache()
    source_files = sorted(SOURCE_DIR.glob("*.json"))
    require(source_files, "data/source must contain category JSON files")
    source_ids = set()
    source_total = 0
    for source_file in source_files:
        category = json.loads(source_file.read_text(encoding="utf-8"))
        validate_source_category(category, source_file.name)
        require(category["id"] not in source_ids, f"duplicate source category id {category['id']}")
        source_ids.add(category["id"])
        source_total += count_entries(category)

    require(DATA_JSON.exists(), "missing dist/discography.json; run python3 scripts/build.py")
    data = json.loads(DATA_JSON.read_text(encoding="utf-8"))
    categories = data.get("categories")
    require(isinstance(categories, list), "discography.json must contain a categories array")
    require(categories, "categories array must not be empty")

    required_category_keys = {"id", "num", "title", "subsections"}
    required_subsection_keys = {"id", "num", "title", "type", "items"}
    for category in categories:
        require(required_category_keys <= category.keys(), f"category is missing keys: {category!r}")
        require(isinstance(category["subsections"], list), f"{category['id']} subsections must be a list")
        require(count_entries(category) > 0, f"{category['id']} must contain entries")
        for subsection in category["subsections"]:
            require(required_subsection_keys <= subsection.keys(), f"subsection is missing keys: {subsection!r}")
            require(isinstance(subsection["items"], list), f"{subsection['id']} items must be a list")
            if category["id"] == "ads":
                require(subsection.get("providers") == ["youtube"], "generated Advertisements & Ringtones must use YouTube provider")
                for item in subsection["items"]:
                    require(item.get("providers") == ["youtube"], "generated Advertisements & Ringtones entries must use YouTube provider")
            if category["id"] == "noncreative":
                expected_providers = expected_noncreative_providers(subsection["id"])
                require(
                    subsection.get("providers") == expected_providers,
                    f"generated Other Work, Institutions & Curation subsection {subsection['id']} must use providers {expected_providers}",
                )
                for item in subsection["items"]:
                    require(
                        item.get("providers") == expected_providers,
                        f"generated Other Work, Institutions & Curation entries in {subsection['id']} must use providers {expected_providers}",
                    )
            if subsection["id"] == "videos-film":
                require(subsection.get("providers") == ["youtube"], "generated Video of Film Songs must use YouTube provider")
            for item_idx, item in enumerate(subsection["items"], start=1):
                item_path = f"{category['id']}:{subsection['id']}[{item_idx}]"
                if item.get("type") == "film":
                    for version_idx, version in enumerate(item.get("versions", []), start=1):
                        validate_links(version.get("links", {}), f"{item_path}.versions[{version_idx}]", category["id"], version.get("linkOverrides"))
                    for single_idx, single in enumerate(item.get("singles", []), start=1):
                        validate_links(single.get("links", {}), f"{item_path}.singles[{single_idx}]", category["id"], single.get("linkOverrides"))
                else:
                    validate_links(item.get("links", {}), item_path, category["id"], item.get("linkOverrides"))

    legacy_data_files = sorted(path.name for path in (ROOT / "data").glob("*.js"))
    require(not legacy_data_files, f"legacy data JS files remain: {', '.join(legacy_data_files)}")

    html = INDEX_HTML.read_text(encoding="utf-8")
    require_analytics_notice(html, "index.html")
    require('<script src="./app.js"></script>' in html, "index.html must load app.js")
    require('src="./data/' not in html, "index.html must not load data as JavaScript")
    require('data-stat-total="true"' in html, "index.html total stat must be data-driven")
    require("data-stat-subsections" in html or "data-stat-categories" in html, "index.html stat cards must declare data scopes")
    require('<nav class="cats" aria-label="Discography sections">' in html, "category nav must expose a sections label")
    require('<nav class="langs" aria-label="Album language filter">' in html, "index.html must include a language filter nav")
    require('</nav>\n  </div>\n\n  <!-- ===== MAIN ===== -->' in html, "category nav must live inside the sticky search bar")
    require("overflow-x: auto" not in html, "category nav must not use horizontal scrolling")
    require(".cats-inner {\n    display: flex;\n    flex-wrap: wrap;" in html, "category nav pills must wrap")
    require(".lang-tamil" in html and ".lang-telugu" in html and ".lang-hindi" in html, "language badges must have per-language colors")
    validate_suggestion_form()
    # The page and the scripts must agree on what marks an extras row.
    require("(background score|original score|score|bgm|instrumentals?|dialogues?)" in (ROOT / "app.js").read_text(encoding="utf-8")
            and "(background score|original score|score|bgm|instrumentals?|dialogues?)" in (ROOT / "scripts" / "build.py").read_text(encoding="utf-8"),
            "app.js and scripts/build.py must use the same extras-row title pattern")
    require("film-instrumentals" not in {s["id"] for s in json.loads((SOURCE_DIR / "01-films.json").read_text(encoding="utf-8"))["subsections"]},
            "film instrumentals belong on a row under their film, not in a section of their own")
    require("bgm-score" not in {s["id"] for s in json.loads((SOURCE_DIR / "01-films.json").read_text(encoding="utf-8"))["subsections"]},
            "background scores belong on a row under their film, not in a section of their own")
    for element_id in ("filter-open", "filter-sheet", "sheet-sections", "sheet-languages", "sheet-years"):
        require(f'id="{element_id}"' in html, f"index.html must include the phone filter sheet element #{element_id}")
    validate_pwa(html)
    validate_explore_page()
    for element_id in ("result-prev", "result-next", "result-position"):
        require(f'id="{element_id}"' in html, f"index.html must include search result navigation element #{element_id}")

    require(WORKFLOW.exists(), "missing GitHub Pages workflow")
    workflow = WORKFLOW.read_text(encoding="utf-8")
    require("actions/deploy-pages" in workflow, "workflow must deploy with actions/deploy-pages")
    require("python3 scripts/build.py" in workflow, "workflow must build generated site data")
    require("--resolve-spotify-albums" in workflow, "workflow must resolve missing film Spotify album links")
    require("--resolve-links" not in workflow, "workflow must not perform generic live provider link resolution")
    require("--search-engine" not in workflow, "workflow must not depend on a live search backend")
    require("SPOTIFY_CLIENT_ID" in workflow, "workflow must pass SPOTIFY_CLIENT_ID to the build")
    require("SPOTIFY_CLIENT_SECRET" in workflow, "workflow must pass SPOTIFY_CLIENT_SECRET to the build")
    require("GOOGLE_API_KEY" not in workflow, "workflow must not depend on GOOGLE_API_KEY")
    require("GOOGLE_CSE_ID" not in workflow, "workflow must not depend on GOOGLE_CSE_ID")

    total = sum(count_entries(category) for category in categories)
    require(total == source_total, f"generated total {total} does not match source total {source_total}")
    gandhi_spotify = find_provider_link(categories, "Gandhi Vs Godse – Ek Yudh", "spotify")
    require(not gandhi_spotify or "open.spotify.com/album/" in gandhi_spotify, "Gandhi Vs Godse Spotify link must be an album URL")

    quality = data.get("quality")
    require(isinstance(quality, dict), "discography.json must contain quality metadata")
    missing_links = quality.get("missingLinks")
    missing_sources = quality.get("missingSources")
    require(isinstance(missing_links, list), "quality.missingLinks must be a list")
    require(isinstance(missing_sources, list), "quality.missingSources must be a list")

    app_js = (ROOT / "app.js").read_text(encoding="utf-8")
    require("function initAnalyticsNotice" in app_js, "app.js must initialize the analytics notice")
    require("analytics-notice-dismissed" in app_js, "app.js must remember dismissed analytics notices")
    require("analytics-notice-close" in app_js, "app.js must wire the analytics notice dismiss control")
    require("gtag('consent" not in app_js, "app.js must not gate analytics behind consent mode")
    for stat_id in ("stat-films", "stat-singles", "stat-ads", "stat-total"):
        require(f"getElementById('{stat_id}')" not in app_js, "app.js must compute hero stats from data-stat attributes")
    require("appleMusic" in app_js, "app.js must support Apple Music links")
    require("web:" in app_js, "app.js must support Web reference links")
    require("const iconSpotify = `<svg viewBox=\"0 0 24 24\" aria-hidden=\"true\"><circle cx=\"12\" cy=\"12\" r=\"11.4\" fill=\"#1DB954\"" in app_js, "app.js must use a green circular Spotify icon")
    require("const iconYouTubeMusic" in app_js, "app.js must use a distinct YouTube Music icon")
    require("className: 'ytmusic'" in app_js, "YouTube Music links must use the ytmusic class")
    require("const iconAppleMusic" in app_js, "app.js must use a distinct Apple Music icon")
    require("'https://music.apple.com/us/search?term=' + encodeURIComponent('A R Rahman ' + q)" in app_js, "Apple Music fallback must use a storefront-scoped search URL")
    require("'https://music.apple.com/search?term=' + encodeURIComponent('A R Rahman ' + q)" not in app_js, "Apple Music fallback must not use the no-storefront search URL")
    require("'https://www.google.com/search?q=' + encodeURIComponent(q + ' spotify')" not in app_js, "Spotify must not fall back to Google search")
    require("'https://open.spotify.com/search/' + encodeURIComponent('A R Rahman ' + q)" in app_js, "Spotify fallback must use Spotify search")
    require("if (!directUrl && !provider.search) return ''" in app_js, "app.js must hide providers without direct links or generated search fallbacks")
    require("youtube:" in app_js, "app.js must support YouTube links")
    require("function filmProviderQuery" in app_js, "app.js must build film provider searches with language context")
    require("function languageKey" in app_js, "app.js must normalize language filter keys")
    require("data-language" in app_js, "film version rows must expose language data for filtering")
    require("const languageContainer = document.getElementById('languages')" in app_js, "app.js must build the language filter")
    require("renderProviderLinks(filmProviderQuery(title, version.language)" in app_js, "film version provider links must search by title and language")
    require("data-quality" in app_js, "app.js must render a data-quality view")
    require("navigateResults" in app_js, "app.js must support result navigation")
    require("active-result" in app_js, "app.js must mark the active search result")

    require(DIST_HTML.exists(), "missing dist/arrahman-discography.html")
    dist_html = DIST_HTML.read_text(encoding="utf-8")
    require_analytics_notice(dist_html, "dist/arrahman-discography.html")
    require("'https://www.google.com/search?q=' + encodeURIComponent(q + ' spotify')" not in dist_html, "dist HTML must not use Google for Spotify fallback search")
    require("'https://open.spotify.com/search/' + encodeURIComponent('A R Rahman ' + q)" in dist_html, "dist HTML must use Spotify search fallback")
    require("'https://music.apple.com/us/search?term=' + encodeURIComponent('A R Rahman ' + q)" in dist_html, "dist HTML must use a storefront-scoped Apple Music search fallback")
    require("'https://music.apple.com/search?term=' + encodeURIComponent('A R Rahman ' + q)" not in dist_html, "dist HTML must not use the no-storefront Apple Music search fallback")

    print(f"OK: {len(categories)} categories, {total} entries")


if __name__ == "__main__":
    main()
