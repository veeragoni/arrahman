#!/usr/bin/env python3
"""Apply a "Suggest a link or fix" issue to the source data.

The site's suggest buttons open a GitHub issue form for one entry, where
someone can paste any mix of provider links and a release date. This script
reads the body of such an issue, finds the entry it names, checks each
value against the same rules validate.py enforces, and writes the changes
into data/source. A workflow then publishes them or opens a pull request.

A change is *verified* only when it fills an empty link and the provider
itself says the page is this work: its public title contains the entry's
title and names no other language than the entry's. A suggestion whose
changes are all verified is safe to publish without review. Everything else
— a link that could not be confirmed, a replacement for an existing link,
any release date — is still applied, but flagged so the workflow opens a
pull request for a maintainer instead.

Safeguards:
- the issue body is untrusted text and is only ever parsed, never executed;
- a URL must be a direct link on the right provider (an album for films,
  though YouTube Music may also be a video, since many soundtracks are only
  there as a jukebox);
- a provider the entry's section does not use is skipped;
- an entry that cannot be identified unambiguously is not touched.

Usage:
    python3 scripts/apply_link_issue.py --body-file issue.md
    python3 scripts/apply_link_issue.py --body-file issue.md --dry-run --summary-file out.md

Exit status: 0 when at least one link was written, 2 when nothing was
applied (the summary says why), 1 on a usage error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build
import discover_albums
from build import slugify

# Form field label -> provider key in the source JSON.
PROVIDER_FIELDS = {
    "spotify link": "spotify",
    "apple music link": "appleMusic",
    "youtube music link": "youtubeMusic",
    "youtube link": "youtube",
}
PROVIDER_NAMES = {
    "spotify": "Spotify",
    "appleMusic": "Apple Music",
    "youtubeMusic": "YouTube Music",
    "youtube": "YouTube",
}
EMPTY_ANSWERS = {"", "_no response_", "no response", "none", "n/a", "-"}
# Share/tracking parameters that are not part of the address.
TRACKING_PARAMS = {"si", "drli", "feature", "pp", "uo", "app", "ls", "utm_source", "utm_medium", "utm_campaign"}
YOUTUBE_HOSTS = {"www.youtube.com", "youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}
URL_PATTERN = re.compile(r"https?://[^\s<>\"')\]]+")
MAX_FIELD_LENGTH = 300
MAX_SOURCES = 3


def parse_issue_form(body):
    """{lower-cased field label: answer} from an issue-form body, which
    GitHub renders as "### Label" headings followed by the answer."""
    fields = {}
    label = None
    lines = []
    for raw in (body or "").replace("\r\n", "\n").split("\n"):
        heading = re.match(r"^###\s+(.*\S)\s*$", raw)
        if heading:
            if label is not None:
                fields[label] = "\n".join(lines).strip()
            label = heading.group(1).strip().lower()
            lines = []
        elif label is not None:
            lines.append(raw)
    if label is not None:
        fields[label] = "\n".join(lines).strip()
    return {
        key: ("" if value.strip().lower() in EMPTY_ANSWERS else value.strip())
        for key, value in fields.items()
    }


def clean_url(text):
    """The first URL in an answer, without tracking parameters."""
    match = URL_PATTERN.search(text or "")
    if not match:
        return ""
    parts = urllib.parse.urlsplit(match.group(0).rstrip(".,;"))
    if parts.scheme != "https":
        parts = parts._replace(scheme="https")
    query = [
        (key, value)
        for key, value in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
        if key.lower() not in TRACKING_PARAMS
    ]
    host = parts.netloc.lower()
    if host == "open.spotify.com":
        # "/intl-xx/album/..." is the same album; no parameter is meaningful.
        path = re.sub(r"^/intl-[a-z-]+/", "/", parts.path)
        return urllib.parse.urlunsplit(("https", host, path, "", ""))
    if host == "music.apple.com":
        # Keep ?i=<track id> out too: entries link albums.
        return urllib.parse.urlunsplit(("https", host, parts.path, "", ""))
    if host in YOUTUBE_HOSTS and (host == "youtu.be" or any(key == "v" for key, _ in query)):
        # A "list=RD..." on a video is YouTube's auto-generated mix for
        # whoever copied the link, not part of the video's address.
        if any(key == "list" and value.startswith("RD") for key, value in query):
            query = [(key, value) for key, value in query if key not in {"list", "start_radio", "index"}]
    return urllib.parse.urlunsplit(("https", host, parts.path, urllib.parse.urlencode(query), ""))


def same_link(existing, url):
    """Whether two links are the same address once tracking parameters are
    dropped. Parameters that pick the page are compared: every YouTube
    video is "watch?v=...", so cutting at "?" made them all look alike."""
    return bool(existing) and clean_url(existing) == clean_url(url)


def fetch_json(url, timeout=15):
    request = urllib.request.Request(url, headers={"User-Agent": "arrahman-discography-suggestions/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def provider_title(provider, url, fetch=fetch_json):
    """The public title of a provider page, or "" when it cannot be read.
    Uses only unauthenticated endpoints: oEmbed for Spotify and YouTube,
    the iTunes lookup for Apple Music."""
    try:
        if provider == "spotify":
            payload = fetch("https://open.spotify.com/oembed?" + urllib.parse.urlencode({"url": url}))
            return payload.get("title", "")
        if provider == "appleMusic":
            match = re.search(r"music\.apple\.com/(\w\w)/album/[^/]+/(?:id)?(\d+)", url)
            if not match:
                return ""
            payload = fetch("https://itunes.apple.com/lookup?" + urllib.parse.urlencode({
                "id": match.group(2), "entity": "album", "country": match.group(1).upper(),
            }))
            results = payload.get("results", [])
            return results[0].get("collectionName", "") if results else ""
        if provider in {"youtube", "youtubeMusic"}:
            # oEmbed is served for www.youtube.com watch and playlist pages.
            target = url.replace("//music.youtube.com/", "//www.youtube.com/")
            if "/browse/" in target:
                return ""
            payload = fetch("https://www.youtube.com/oembed?" + urllib.parse.urlencode({"url": target, "format": "json"}))
            return payload.get("title", "")
    except (urllib.error.URLError, OSError, ValueError, KeyError, IndexError):
        return ""
    return ""


def title_confirms(subject, title):
    """True when a provider page's title is recognisably this entry."""
    if not title or not build.label_in_name(subject.get("label", ""), title):
        return False
    # A background score offered for the soundtrack row (or the reverse) is
    # exactly the mix-up a reviewer should see.
    if not build.kinds_agree(subject.get("label", ""), title):
        return False
    expected = build.spotify_expected_language(subject)
    detected = build.detected_spotify_languages(title)
    return not (expected and detected and expected not in detected)


def parse_release_date(text):
    """"DD-MM-YYYY" from an answer in that form or as YYYY-MM-DD; "" when it
    is not a real calendar date."""
    from datetime import date

    match = re.search(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\b", text or "")
    if match:
        day, month, year = (int(part) for part in match.groups())
    else:
        match = re.search(r"\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b", text or "")
        if not match:
            return ""
        year, month, day = (int(part) for part in match.groups())
    try:
        return date(year, month, day).strftime("%d-%m-%Y")
    except ValueError:
        return ""


def write_field(source_dir, subject, key, value, link=False, override=False):
    """Set a link or a top-level field on the source entry a subject points
    at, replacing whatever was there. With ``override`` the link's provider
    is added to the row's "linkOverrides": a maintainer vouched for it."""
    path, category, target = discover_albums.locate_source_target(source_dir, subject)
    if not path or target is None:
        return False
    if link:
        target.setdefault("links", {})[key] = value
        overrides = [provider for provider in target.get("linkOverrides", []) if provider != key]
        if override:
            overrides.append(key)
        if overrides:
            target["linkOverrides"] = overrides
        else:
            target.pop("linkOverrides", None)
    else:
        target[key] = value
    path.write_text(json.dumps(category, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return True


def find_targets(entry, language="", section=""):
    """Source entries the suggestion could mean: same title, and the same
    language and section when the issue gives them."""
    wanted = slugify(entry)
    wanted_language = slugify(language)
    wanted_section = slugify(section)
    matches = []
    for subject, target in build.iter_link_targets(build.load_source_categories()):
        if not wanted or slugify(subject.get("label", "")) != wanted:
            continue
        if wanted_language and slugify(subject.get("language", "")) != wanted_language:
            continue
        matches.append((subject, target))
    if len(matches) > 1 and wanted_section:
        # The site sends "Category / Subsection"; a subsection title may
        # itself contain a slash, so compare the whole thing, then fall back
        # to the category alone.
        def filed_under(subject, with_subsection):
            parts = [subject.get("category", "")] + ([subject.get("subsection", "")] if with_subsection else [])
            return slugify(" ".join(parts))

        exact = [pair for pair in matches if filed_under(pair[0], True) == wanted_section]
        by_category = [pair for pair in matches if wanted_section.startswith(filed_under(pair[0], False))]
        matches = exact or by_category or matches
    return matches


def describe(subject):
    language = f" ({subject['language']})" if subject.get("language") else ""
    return f"{subject.get('label', '')}{language} — {subject.get('category', '')} / {subject.get('subsection', '')}"


def apply_suggestion(fields, source_dir=None, dry_run=False, title_of=None, trusted=False):
    """Apply one parsed suggestion. Returns (applied, notes): the changes
    written as [(field, value, verified)] — field is a provider key or
    "date" — and human-readable lines explaining everything that was and
    was not done. ``title_of`` looks up a provider page's title; without it
    nothing counts as verified. ``trusted`` means a maintainer submitted it:
    a link of the right provider is then accepted even where the entry
    normally wants another kind (a playlist where a film wants an album).
    Every link a maintainer vouched for is recorded on the row, and the
    weekly update never replaces or drops it, whoever it is credited to."""
    source_dir = source_dir or build.SOURCE_DIR
    notes = []
    entry = fields.get("entry", "")[:MAX_FIELD_LENGTH]
    if not entry:
        return [], ["The form has no **Entry** title, so there is nothing to match."]

    suggested = {}
    for field, provider in PROVIDER_FIELDS.items():
        answer = fields.get(field, "")
        if not answer:
            continue
        url = clean_url(answer)
        if not url:
            notes.append(f"- {PROVIDER_NAMES[provider]}: no link found in the answer.")
            continue
        suggested[provider] = url
    date_answer = fields.get("release date", "")
    new_date = parse_release_date(date_answer)
    if date_answer and not new_date:
        notes.append(f"- Release date: `{date_answer[:40]}` is not a date in DD-MM-YYYY form.")
    # Links in the "Source or notes" answer are citations for the entry.
    new_sources = []
    for found in URL_PATTERN.findall(fields.get("source or notes", "")):
        source = found.rstrip(".,;")
        if source not in new_sources:
            new_sources.append(source)
    new_sources = new_sources[:MAX_SOURCES]
    if not suggested and not new_date and not new_sources:
        return [], notes + ["No links, release date or source were given."]

    targets = find_targets(entry, fields.get("language", ""), fields.get("section", ""))
    if not targets:
        return [], notes + [
            f"No entry titled **{entry}** was found"
            + (f" in language **{fields['language']}**" if fields.get("language") else "")
            + ". Check the title matches the site exactly."
        ]
    if len(targets) > 1:
        listing = "\n".join(f"  - {describe(subject)}" for subject, _ in targets[:10])
        return [], notes + [
            f"**{entry}** matches {len(targets)} entries, so it is not clear which one is meant:\n{listing}\n"
            "Add the language or section to the issue and it will be retried."
        ]

    subject, target = targets[0]
    notes.insert(0, f"Entry: **{describe(subject)}**")
    applied = []
    for provider, url in suggested.items():
        name = PROVIDER_NAMES[provider]
        existing = (target.get("links") or {}).get(provider, "")
        if provider not in subject.get("providers", []):
            notes.append(f"- {name}: this section does not show {name} links; skipped.")
        elif (
            not build.provider_url_allowed(provider, url, subject)
            and trusted
            and build.provider_url_allowed(provider, url, subject, override=True)
            and not same_link(existing, url)
        ):
            if dry_run or write_field(source_dir, subject, provider, url, link=True, override=True):
                applied.append((provider, url, False))
                replaced = f"**replaces** `{existing}` with" if existing else "added"
                notes.append(
                    f"- {name}: {replaced} `{url}` — accepted on a maintainer's override "
                    f"(this entry normally takes an album link)."
                )
            else:
                notes.append(f"- {name}: could not be written to the source file.")
        elif not build.provider_url_allowed(provider, url, subject):
            rule = ""
            if subject.get("categoryId") == "films" and provider in build.FILM_SOUNDTRACK_URL_PATTERNS:
                rule = " Films need an album link, not a song or playlist. A maintainer can override this by opening or editing the suggestion themselves."
            notes.append(f"- {name}: `{url}` is not a direct {name} link this entry accepts.{rule}")
        elif same_link(existing, url):
            notes.append(f"- {name}: already linked to this address.")
        elif dry_run or write_field(source_dir, subject, provider, url, link=True, override=trusted):
            title = title_of(provider, url) if title_of else ""
            # Only a new link can go out unreviewed; a replacement never does.
            verified = not existing and title_confirms(subject, title)
            applied.append((provider, url, verified))
            page = f"the page is titled \"{title}\"" if title else "the page title could not be read"
            if existing:
                notes.append(f"- {name}: **replaces** `{existing}` with `{url}` — needs review; {page}.")
            elif verified:
                notes.append(f"- {name}: added `{url}` — confirmed, {page}.")
            else:
                notes.append(f"- {name}: added `{url}` — **needs review**, {page}.")
        else:
            notes.append(f"- {name}: could not be written to the source file.")

    if new_date:
        existing = target.get("date", "")
        if existing == new_date:
            notes.append(f"- Release date: already {new_date}.")
        elif dry_run or write_field(source_dir, subject, "date", new_date):
            applied.append(("date", new_date, False))
            change = f"**changes** {existing} to {new_date}" if existing else f"set to {new_date}"
            notes.append(f"- Release date: {change} — needs review.")
        else:
            notes.append("- Release date: could not be written to the source file.")

    existing_sources = list(target.get("sources") or [])
    for source in new_sources:
        if source in existing_sources:
            notes.append(f"- Source: `{source}` is already cited.")
            continue
        existing_sources.append(source)
        if dry_run or write_field(source_dir, subject, "sources", list(existing_sources)):
            # A citation cannot be checked by a script; it always gets reviewed.
            applied.append(("source", source, False))
            notes.append(f"- Source: added `{source}` — needs review.")
        else:
            notes.append("- Source: could not be written to the source file.")
    return applied, notes


def already_in_place(applied, notes):
    """True when nothing was applied only because the site already has
    everything the suggestion asks for (every item says "already"), so a
    maintainer's approval can simply close it."""
    items = [note for note in notes if note.startswith("- ")]
    return not applied and bool(items) and all("already" in note for note in items)


def render_summary(applied, notes, fields):
    lines = []
    lines.append(
        f"Applied {len(applied)} change{'s' if len(applied) != 1 else ''} from this suggestion."
        if applied else "Nothing could be applied automatically."
    )
    lines.append("")
    lines.extend(notes)
    remark = fields.get("source or notes", "")
    if remark:
        quoted = "\n".join(f"> {line}" for line in remark[:1500].split("\n"))
        lines.extend(["", "Submitter's source or notes:", "", quoted])
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--body-file", type=Path, required=True, help="File holding the issue body")
    parser.add_argument("--summary-file", type=Path, help="Write a Markdown summary of the outcome here")
    parser.add_argument("--result-file", type=Path,
                        help="Write {applied, verified} as JSON here, for the workflow to branch on")
    parser.add_argument("--no-verify", action="store_true", help="Skip looking up page titles (nothing is verified)")
    parser.add_argument("--dry-run", action="store_true", help="Report what would change without writing files")
    parser.add_argument("--trusted", action="store_true",
                        help="A maintainer submitted this: accept links the entry's usual rule would refuse "
                             "(e.g. a playlist for a film) and record the override on the row")
    args = parser.parse_args()

    fields = parse_issue_form(args.body_file.read_text(encoding="utf-8"))
    applied, notes = apply_suggestion(
        fields, dry_run=args.dry_run, title_of=None if args.no_verify else provider_title,
        trusted=args.trusted,
    )
    summary = render_summary(applied, notes, fields)
    if args.summary_file:
        args.summary_file.write_text(summary, encoding="utf-8")
    if args.result_file:
        args.result_file.write_text(json.dumps({
            "applied": len(applied),
            # Safe to publish unreviewed only when every change is confirmed.
            "verified": bool(applied) and all(verified for _, _, verified in applied),
            # Nothing to add: the site already has all of it.
            "done": already_in_place(applied, notes),
        }), encoding="utf-8")
    print(summary)
    return 0 if applied else 2


if __name__ == "__main__":
    sys.exit(main())
