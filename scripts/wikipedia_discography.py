#!/usr/bin/env python3
"""Extract A. R. Rahman's discography from Wikipedia as structured data and
reconcile it against the curated source JSON.

The Wikipedia article is the "what exists" signal: films appear there (often
in the Upcoming table) long before a soundtrack reaches any streaming
provider, so the Spotify-driven discovery in discover_albums.py cannot see
them. This script closes that gap in two steps:

1. Extraction. The rendered article is fetched through the MediaWiki API and
   every wikitable is flattened (rowspan/colspan expanded) into records that
   are written to data/cache/wikipedia-discography.json.
2. Reconciliation against data/source/01-films.json:
   - a film waiting under Forthcoming / Announced / No Updates that Wikipedia
     now lists as released moves to Films, keeping any links it had;
   - a released film with no curated entry is added to Films;
   - an unreleased film with no curated entry is added to Forthcoming;
   - films without a release date get one from their own Wikipedia article,
     which is what the site sorts by.
   Films is the subsection the provider backfills in discover_albums.py
   search, and they take the newest link-less entries first.

Usage:
    python3 scripts/wikipedia_discography.py              # extract + reconcile
    python3 scripts/wikipedia_discography.py --dry-run    # report only
    python3 scripts/wikipedia_discography.py --extract-only
    python3 scripts/wikipedia_discography.py --html-file saved.html --dry-run

No credentials are required.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
import urllib.request
from datetime import date
from difflib import SequenceMatcher
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build
from build import SOURCE_DIR, normalize_search_text, slugify

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT_PATH = build.WIKIPEDIA_SNAPSHOT
WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
WIKIPEDIA_PAGE = "A._R._Rahman_discography"
WIKIPEDIA_PAGE_URL = f"https://en.wikipedia.org/wiki/{WIKIPEDIA_PAGE}"
USER_AGENT = "arrahman-discography-discovery/1.0 (static fan archive; weekly sync)"
SCHEMA_VERSION = 1

FILMS_CATEGORY_ID = "films"
FILMS_MAIN_SUBSECTION_ID = "films-main"
FORTHCOMING_SUBSECTION_ID = "forthcoming"
AUTO_NOTE = "Auto-added from Wikipedia discography"
GRADUATED_NOTE = "Listed as released on Wikipedia"
# Film subsections that hold projects without a released soundtrack. The
# provider backfills skip them, so a film must leave them once it releases.
PENDING_SUBSECTION_IDS = frozenset(build.FILM_LINK_AUDIT_EXCLUDED_SUBSECTIONS)

# The article's top-level section that lists composed film scores. Its
# sub-sections are decade tables plus "Upcoming".
FILM_SCORES_SECTION = "original scores"
UPCOMING_SUBSECTION = "upcoming"
# The per-language title matrix; used to add dubbed versions of a new film.
SOUNDTRACKS_SECTION = "original soundtracks"

# Header text -> record field. Anything else is kept under its slugified name
# so a table gaining a column never loses data.
HEADER_FIELDS = {
    "year": "year",
    "title": "title",
    "film": "title",
    "album": "title",
    "song": "title",
    "details": "title",
    "director": "director",
    "language": "language",
    "notes": "notes",
    "note": "notes",
}

# Wikipedia language cell -> the language label used by film versions in the
# source JSON. Every real language keeps its own name ("Marathi", not
# "Other"). "Sound" marks a dialogue-free film (the article links it to
# "Sound film"); the curated data files those under whichever language the
# album shipped in, so it, and anything unrecognised, maps to "Other".
LANGUAGE_LABELS = {
    name.lower(): name
    for name in (
        "Tamil", "Telugu", "Hindi", "Malayalam", "Kannada", "Marathi",
        "Bengali", "Punjabi", "Gujarati", "Urdu", "Odia", "Assamese",
        "Bhojpuri", "Konkani", "Tulu", "Sanskrit", "Sinhala", "English",
        "Mandarin", "Japanese", "Arabic", "Persian", "French", "Korean",
    )
}
LANGUAGE_SPLIT_PATTERN = re.compile(r"\s*(?:/|,|;|&|\band\b|\n)\s*", re.IGNORECASE)

# Filler that differs between a Wikipedia title and a curated one without
# making them different works ("Ramayana: Part 1" vs "Ramayana (Introduction)"
# are told apart by the remaining content tokens, not by these).
TITLE_NOISE_TOKENS = {
    "the", "a", "an", "of", "and", "film", "movie", "soundtrack", "ost",
    "score", "original", "motion", "picture", "single", "singles",
    "web", "series", "tv", "documentary",
}
ROMAN_NUMERALS = {"i": "1", "ii": "2", "iii": "3", "iv": "4"}
SEQUEL_WORDS = {"part", "chapter", "vol", "volume"}
# Transliterations of the same title differ by a letter or two ("Pudhiya
# Mugam" / "Puthiya Mugam", "Ufff" / "Uff"); anything at least this similar
# is the same work, provided the numbers in both titles agree.
FUZZY_TITLE_RATIO = 0.86
# Columns of the "Original soundtracks" table, which lists one film per row
# with its title in each language it was released in.
MATRIX_LANGUAGE_COLUMNS = {"tamil", "hindi", "telugu", "malayalam", "kannada", "english", "other languages"}


# ---------------------------------------------------------------------------
# HTML table extraction
# ---------------------------------------------------------------------------

def _class_set(attrs):
    return set((dict(attrs).get("class") or "").split())


def _span(attrs, name):
    # Browsers read the leading digits and ignore trailing junk, and the
    # article does contain typos such as rowspan=8" — do the same.
    match = re.match(r"\s*(\d+)", str(dict(attrs).get(name) or ""))
    return max(1, int(match.group(1))) if match else 1


class WikiTableParser(HTMLParser):
    """Collect every ``wikitable`` in rendered article HTML along with the
    section headings above it. Cells keep their text, their first article
    link and their row/column spans; footnote markers and hidden sort keys
    are dropped."""

    VOID_TAGS = {"br", "img", "hr", "input", "meta", "link", "wbr", "col"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self.headings = {}       # level -> text
        self._heading_level = 0
        self._heading_text = []
        self._table = None
        self._table_depth = 0
        self._row = None
        self._cell = None
        self._caption = None
        self._skip_stack = []    # tags whose content is being ignored
        self._open_tags = []

    # -- helpers -----------------------------------------------------------

    def _skipping(self):
        return bool(self._skip_stack)

    def _should_skip(self, tag, attrs):
        if tag in {"style", "script"}:
            return True
        classes = _class_set(attrs)
        if tag == "sup" and "reference" in classes:
            return True
        if classes & {"sortkey", "mw-editsection", "noprint", "sr-only"}:
            return True
        style = (dict(attrs).get("style") or "").replace(" ", "").lower()
        return "display:none" in style

    # -- parser callbacks --------------------------------------------------

    def handle_starttag(self, tag, attrs):
        if tag in self.VOID_TAGS:
            if tag == "br" and self._cell is not None and not self._skipping():
                self._cell["parts"].append("\n")
            return
        self._open_tags.append(tag)
        if self._skipping() or self._should_skip(tag, attrs):
            self._skip_stack.append(len(self._open_tags))
            return

        if tag in {"h2", "h3", "h4"} and self._table is None:
            self._heading_level = int(tag[1])
            self._heading_text = []
        elif tag == "table":
            if self._table is None:
                if "wikitable" in _class_set(attrs):
                    self._table = {"rows": [], "caption": ""}
                    self._table_depth = 1
            else:
                self._table_depth += 1
        elif self._table is not None and self._table_depth == 1:
            if tag == "caption":
                self._caption = []
            elif tag == "tr":
                self._row = []
            elif tag in {"td", "th"} and self._row is not None:
                self._cell = {
                    "header": tag == "th",
                    "parts": [],
                    "link": "",
                    "rowspan": _span(attrs, "rowspan"),
                    "colspan": _span(attrs, "colspan"),
                }
            elif tag == "a" and self._cell is not None and not self._cell["link"]:
                href = dict(attrs).get("href") or ""
                if href.startswith("/wiki/") and ":" not in href[len("/wiki/"):]:
                    self._cell["link"] = urllib.parse.unquote(href[len("/wiki/"):]).split("#")[0]

    def handle_endtag(self, tag):
        if tag in self.VOID_TAGS:
            return
        # Tolerate unbalanced markup: unwind to the matching open tag.
        while self._open_tags and self._open_tags[-1] != tag:
            self._pop()
        if self._open_tags:
            self._pop()

    def _pop(self):
        depth = len(self._open_tags)
        tag = self._open_tags.pop()
        if self._skip_stack and self._skip_stack[-1] == depth:
            self._skip_stack.pop()
            return
        if self._skipping():
            return

        if tag in {"h2", "h3", "h4"} and self._heading_level == int(tag[1]) and self._table is None:
            level = self._heading_level
            self.headings[level] = _clean_text("".join(self._heading_text))
            for deeper in [key for key in self.headings if key > level]:
                del self.headings[deeper]
            self._heading_level = 0
        elif tag == "table" and self._table is not None:
            self._table_depth -= 1
            if self._table_depth == 0:
                self._table["section"] = self.headings.get(2, "")
                self._table["subsection"] = self.headings.get(3, "")
                self.tables.append(self._table)
                self._table = None
                self._row = None
                self._cell = None
        elif self._table is not None and self._table_depth == 1:
            if tag == "caption" and self._caption is not None:
                self._table["caption"] = _clean_text("".join(self._caption))
                self._caption = None
            elif tag in {"td", "th"} and self._cell is not None:
                self._cell["text"] = _clean_text("".join(self._cell.pop("parts")))
                self._row.append(self._cell)
                self._cell = None
            elif tag == "tr" and self._row is not None:
                if self._row:
                    self._table["rows"].append(self._row)
                self._row = None

    def handle_data(self, data):
        if self._skipping():
            return
        if self._heading_level and self._table is None:
            self._heading_text.append(data)
        elif self._caption is not None:
            self._caption.append(data)
        elif self._cell is not None:
            self._cell["parts"].append(data)


def _clean_text(value):
    lines = [" ".join(line.split()) for line in str(value or "").replace("\xa0", " ").split("\n")]
    return "\n".join(line for line in lines if line)


def expand_table(rows):
    """Flatten rowspan/colspan so every row is a full list of cells.
    Returns (header_texts, body_rows) where each body row is a list of cell
    dicts aligned with the header."""
    grid = []
    carry = {}  # column -> (cell, rows remaining)
    for row in rows:
        out = []
        column = 0
        cells = list(row)
        while cells or column in carry:
            if column in carry:
                cell, remaining = carry[column]
                out.append(cell)
                if remaining > 1:
                    carry[column] = (cell, remaining - 1)
                else:
                    del carry[column]
                column += 1
                continue
            cell = cells.pop(0)
            for _ in range(cell["colspan"]):
                out.append(cell)
                if cell["rowspan"] > 1:
                    carry[column] = (cell, cell["rowspan"] - 1)
                column += 1
        grid.append(out)

    header = []
    body = []
    for row in grid:
        if row and all(cell["header"] for cell in row):
            # Multi-row headers: the last all-header row before data wins.
            if not body:
                header = [cell["text"] for cell in row]
            continue
        body.append(row)
    return header, body


def header_field(text):
    key = normalize_search_text(text)
    return HEADER_FIELDS.get(key) or slugify(text).replace("-", "_") or "column"


def parse_year(text):
    """(year, yearText). Non-numeric cells ("TBA") keep only the text."""
    cleaned = _clean_text(text)
    match = re.search(r"(?:19|20)\d{2}", cleaned)
    return (int(match.group(0)) if match else None), cleaned


def clean_title(text):
    title = _clean_text(text).split("\n")[0]
    return title.strip().strip("\"“”").strip()


def table_records(table):
    """Turn one parsed table into a list of plain record dicts."""
    header, body = expand_table(table["rows"])
    fields = [header_field(text) for text in header]
    if "title" not in fields:
        if is_language_matrix(header):
            return matrix_records(header, body)
        return []
    records = []
    previous_year_cell = None
    for row in body:
        # A broken rowspan on the year column leaves later rows one cell
        # short with the title first; re-attach the year they belong to.
        if fields[0] == "year" and row:
            if len(row) == len(fields) - 1 and previous_year_cell and not parse_year(row[0]["text"])[0]:
                row = [previous_year_cell] + row
            else:
                previous_year_cell = row[0]
        record = {}
        for field, cell in zip(fields, row):
            text = cell["text"]
            if field == "year":
                year, year_text = parse_year(text)
                if year:
                    record["year"] = year
                if year_text and str(year) != year_text:
                    record["yearText"] = year_text
            elif field == "title":
                record["title"] = clean_title(text)
                if cell["link"]:
                    record["article"] = cell["link"]
            elif text and field not in record:
                record[field] = text.replace("\n", " / ") if field == "language" else text.replace("\n", " ")
        if record.get("title"):
            records.append(record)
    return records


def is_language_matrix(header):
    columns = {normalize_search_text(text) for text in header}
    return len(columns & MATRIX_LANGUAGE_COLUMNS) >= 2


def matrix_version(column, cell):
    """One language version from a matrix cell. The language comes from the
    column, or from a trailing "(Telugu)" qualifier in catch-all columns;
    other qualifiers such as a dub's year are dropped from the title."""
    text = " ".join(cell["text"].split())
    language = column if normalize_search_text(column) != "other languages" else ""
    title = text
    for qualifier in re.findall(r"\(([^)]*)\)", text):
        key = normalize_search_text(qualifier)
        if key in LANGUAGE_LABELS or key in MATRIX_LANGUAGE_COLUMNS or re.fullmatch(r"[a-z]+", key) and not language:
            language = language or qualifier.strip()
            title = title.replace(f"({qualifier})", " ")
        elif re.fullmatch(r"(?:19|20)\d{2}", key):
            title = title.replace(f"({qualifier})", " ")
    title = " ".join(re.sub(r"[♦†‡*#]", " ", title).split())
    version = {"language": language or "Other", "title": title}
    if cell["link"]:
        version["article"] = cell["link"]
    return version


def matrix_records(header, body):
    records = []
    for row in body:
        record = {}
        versions = []
        for column, cell in zip(header, row):
            if normalize_search_text(column) == "year":
                year, year_text = parse_year(cell["text"])
                if year:
                    record["year"] = year
                elif year_text:
                    record["yearText"] = year_text
            elif cell["text"] and not any(cell is seen for seen in record.get("_cells", [])):
                record.setdefault("_cells", []).append(cell)
                version = matrix_version(column, cell)
                if version["title"]:
                    versions.append(version)
        record.pop("_cells", None)
        if versions:
            record["title"] = versions[0]["title"]
            record["versions"] = versions
            records.append(record)
    return records


def extract_discography(html):
    """Structured sections from rendered article HTML."""
    parser = WikiTableParser()
    parser.feed(html)
    parser.close()
    sections = []
    for table in parser.tables:
        records = table_records(table)
        if not records:
            continue
        section = table.get("section", "")
        subsection = table.get("subsection", "")
        section_id = "/".join(slugify(part) for part in (section, subsection) if part)
        existing = next((item for item in sections if item["id"] == section_id), None)
        if existing:
            existing["entries"].extend(records)
            continue
        sections.append({
            "id": section_id,
            "section": section,
            "subsection": subsection,
            "kind": section_kind(section, subsection),
            "entries": records,
        })
    return sections


def section_kind(section, subsection):
    if normalize_search_text(section) == FILM_SCORES_SECTION:
        if normalize_search_text(subsection) == UPCOMING_SUBSECTION:
            return "film-upcoming"
        return "film"
    if normalize_search_text(section) == SOUNDTRACKS_SECTION:
        return "film-versions"
    return "other"


# ---------------------------------------------------------------------------
# Fetch + snapshot
# ---------------------------------------------------------------------------

def fetch_article(page=WIKIPEDIA_PAGE, timeout=30):
    """(html, revision id) for the rendered article via the MediaWiki API."""
    params = urllib.parse.urlencode({
        "action": "parse",
        "page": page,
        "prop": "text|revid",
        "format": "json",
        "formatversion": 2,
        "redirects": 1,
        "disableeditsection": 1,
        "disablelimitreport": 1,
    })
    request = urllib.request.Request(f"{WIKIPEDIA_API}?{params}", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if "error" in payload:
        raise RuntimeError(f"MediaWiki API error: {payload['error'].get('info', payload['error'])}")
    parsed = payload.get("parse") or {}
    return parsed.get("text", ""), parsed.get("revid")


FILM_DATE_TEMPLATE = re.compile(r"\{\{\s*(?:film|start)[ _]date\s*\|([^{}]*)\}\}", re.IGNORECASE)
RELEASED_FIELD = re.compile(r"^\s*\|\s*(?:released|release_date)\s*=(.*(?:\n(?!\s*[|}]).*)*)", re.IGNORECASE | re.MULTILINE)


def parse_film_release_date(wikitext):
    """General release date ("dd-mm-yyyy") from a film article's infobox.

    ``{{Film date|2026|10|27|Academy Museum|2026|11|05|India|df=y}}`` lists a
    premiere before the general release, so the latest complete date wins.
    Returns "" when the infobox has no full date."""
    field = RELEASED_FIELD.search(wikitext or "")
    if not field:
        return ""
    dates = []
    for template in FILM_DATE_TEMPLATE.finditer(field.group(1)):
        numbers = []
        for part in template.group(1).split("|"):
            part = part.strip()
            if part.isdigit():
                numbers.append(int(part))
                if len(numbers) == 3:
                    try:
                        dates.append(date(*numbers))
                    except ValueError:
                        pass
                    numbers = []
            else:
                numbers = []
    return max(dates).strftime("%d-%m-%Y") if dates else ""


def fetch_release_dates(pages, timeout=30):
    """{page: "dd-mm-yyyy"} for the film articles that state a release date.
    ``pages`` are article names or plain titles; redirects are followed."""
    results = {}
    pages = list(dict.fromkeys(page for page in pages if page))
    for start in range(0, len(pages), 50):
        batch = pages[start:start + 50]
        params = urllib.parse.urlencode({
            "action": "query",
            "prop": "revisions",
            "rvprop": "content",
            "rvslots": "main",
            "rvsection": 0,
            "redirects": 1,
            "format": "json",
            "formatversion": 2,
            "titles": "|".join(batch),
        })
        request = urllib.request.Request(f"{WIKIPEDIA_API}?{params}", headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            query = json.loads(response.read().decode("utf-8")).get("query", {})
        resolved = {page: page for page in batch}
        for step in ("normalized", "redirects"):
            mapping = {item["from"]: item["to"] for item in query.get(step, [])}
            resolved = {page: mapping.get(target, target) for page, target in resolved.items()}
        dates = {}
        for page in query.get("pages", []):
            revisions = page.get("revisions") or []
            if revisions:
                content = ((revisions[0].get("slots") or {}).get("main") or {}).get("content", "")
                dates[page.get("title", "")] = parse_film_release_date(content)
        for page, target in resolved.items():
            if dates.get(target):
                results[page] = dates[target]
    return results


def load_snapshot(path=SNAPSHOT_PATH):
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def build_snapshot(sections, revid, previous=None):
    """Snapshot dict. The revision id only advances when the extracted data
    changes, so unrelated article edits do not churn the repository."""
    previous = previous or {}
    if previous.get("sections") == sections and previous.get("schemaVersion") == SCHEMA_VERSION:
        return previous
    return {
        "schemaVersion": SCHEMA_VERSION,
        "source": WIKIPEDIA_PAGE_URL,
        "revisionId": revid,
        "sections": sections,
    }


def save_snapshot(snapshot, path=SNAPSHOT_PATH):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def entry_keys(sections):
    return {
        (section["id"], slugify(entry.get("title", "")), entry.get("year"))
        for section in sections
        for entry in section.get("entries", [])
    }


# ---------------------------------------------------------------------------
# Reconciliation against curated source data
# ---------------------------------------------------------------------------

def match_tokens(title):
    """Order-free content tokens of a title, with sequel numbering unified
    ("Part 1" / "Part One" / ": I" all contribute "1")."""
    text = normalize_search_text(title)
    text = re.sub(r"\bone\b", "1", text)
    text = re.sub(r"\btwo\b", "2", text)
    tokens = []
    for token in text.split():
        token = ROMAN_NUMERALS.get(token, token)
        if token in TITLE_NOISE_TOKENS or token in SEQUEL_WORDS:
            continue
        tokens.append(token)
    return frozenset(tokens)


def compact_key(title):
    """Spacing/punctuation-free key so "Moon Walk" equals "MoonWalk"."""
    return "".join(
        ROMAN_NUMERALS.get(token, token)
        for token in normalize_search_text(title).split()
        if token not in TITLE_NOISE_TOKENS and token not in SEQUEL_WORDS
    )


def number_tokens(title):
    return frozenset(token for token in match_tokens(title) if token.isdigit())


def strip_qualifiers(title):
    """Drop bracketed qualifiers: "Genie (Single)" -> "Genie"."""
    return re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", str(title or "")).strip()


def strip_subtitle(title):
    """Drop a descriptive subtitle: "Nayak: The Real Hero" -> "Nayak". A
    sequel marker is not a subtitle, so "Ramayana: Part 1" is left alone."""
    head, separator, tail = str(title or "").partition(":")
    if not separator or not head.strip() or number_tokens(tail) or not match_tokens(tail):
        return str(title or "")
    return head.strip()


def title_variants(title):
    """Every spelling a title can be matched under: the title itself, the
    title without bracketed qualifiers or subtitle, and each side of a "/"
    alias."""
    variants = []
    stripped = strip_qualifiers(title)
    for candidate in [title, stripped, strip_subtitle(stripped)]:
        # "A / B" and "Aadujeevitham-The Goat Life" both carry two names.
        for part in [candidate] + re.split(r"\s*/\s*|(?<=\w{5})-(?=\w{3})", candidate or ""):
            part = (part or "").strip()
            if part and part not in variants:
                variants.append(part)
    return variants


def titles_match(wiki_title, curated_title, fuzzy=True):
    for left in title_variants(wiki_title):
        left_tokens = match_tokens(left)
        left_compact = compact_key(left)
        if not left_tokens:
            continue
        for right in title_variants(curated_title):
            right_compact = compact_key(right)
            if left_tokens == match_tokens(right):
                return True
            if left_compact and left_compact == right_compact:
                return True
            if (
                fuzzy
                and min(len(left_compact), len(right_compact)) >= 4
                and number_tokens(left) == number_tokens(right)
                and SequenceMatcher(None, left_compact, right_compact).ratio() >= FUZZY_TITLE_RATIO
            ):
                return True
    return False


def curated_titles(categories):
    """[(title, year, categoryId, subsectionId)] for every curated entry."""
    titles = []
    for subject, _target in build.iter_link_targets(categories):
        label = subject.get("label", "")
        # A film's single is not a title of its own.
        if label and subject.get("type") != "filmSingle":
            titles.append((
                label,
                subject.get("versionYear") or subject.get("year"),
                subject.get("categoryId", ""),
                subject.get("subsectionId", ""),
            ))
    return titles


def article_title(entry):
    """Human title of the linked article ("The Goat Life" for a row displayed
    as "Aadujeevitham"), without disambiguation suffixes."""
    article = (entry.get("article") or "").replace("_", " ")
    return strip_qualifiers(article)


def entry_names(entry):
    names = [entry.get("title", "")]
    linked = article_title(entry)
    if linked and linked not in names:
        names.append(linked)
    return names


def find_curated(entry, titles, upcoming=False, year_tolerance=2):
    """The curated (title, year, categoryId, subsectionId) a Wikipedia record
    corresponds to, or None. Released films must agree on year (within a
    small tolerance, since dubs and soundtracks drift); upcoming rows carry
    placeholder years, so they match on title alone. An entry that is filed
    as a finished work wins over one still parked in a pending subsection."""
    names = entry_names(entry)
    year = entry.get("year")
    pending_match = None
    for curated in titles:
        label, curated_year = curated[0], curated[1]
        pending = is_pending_subsection(curated[2], curated[3])
        if not upcoming and not pending and year and curated_year and abs(int(year) - int(curated_year)) > year_tolerance:
            continue
        if any(titles_match(name, label) for name in names):
            if not pending:
                return curated
            pending_match = pending_match or curated
    return pending_match


def is_pending_subsection(category_id, subsection_id):
    return category_id == FILMS_CATEGORY_ID and subsection_id in PENDING_SUBSECTION_IDS


def release_fits_pending_film(release_year, film_year=None, today=None):
    """Whether a release from ``release_year`` can belong to a film that has
    not come out yet. A film with a year (its own, or Wikipedia's) takes
    releases within a year of it: Inji Vellam (2027) has 2026 singles. A film
    Wikipedia lists as TBA is due this year or later, so its releases are at
    most a year old. Anything older is another album that shares the name."""
    if not release_year:
        return True
    today = today or date.today()
    if film_year:
        return abs(int(release_year) - int(film_year)) <= 1
    return int(release_year) >= today.year - 1


def pending_film_year(item, sections=(), today=None):
    """A pending film's year: its own, else the one Wikipedia gives it. Only
    unreleased rows count: "Slumdog Millionaire [Sequel]" is not the 2008
    film its title matches."""
    if item.get("year"):
        return int(item["year"])
    names = [item.get("title", "")] + list(item.get("aliases") or [])
    for section in sections:
        if section.get("kind") not in {"film", "film-upcoming"}:
            continue
        for entry in section.get("entries", []):
            if entry.get("year") and not is_released(entry, section, today) and any(
                titles_match(wiki_name, name) for wiki_name in entry_names(entry) for name in names
            ):
                return int(entry["year"])
    return None


def drop_mismatched_pending_links(sections=(), source_dir=SOURCE_DIR, dry_run=False, today=None):
    """Take album links and singles off Forthcoming / Announced / No Updates
    films when their release year does not fit the film's (see
    release_fits_pending_film), so a same-named album from years ago never
    stands in for a film still to come. Returns the number of entries
    changed."""
    path, category = build.find_source_category(source_dir, FILMS_CATEGORY_ID)
    if not path or not category:
        return 0
    changed = 0
    for subsection in category.get("subsections", []):
        if subsection.get("id") not in PENDING_SUBSECTION_IDS:
            continue
        for item in subsection.get("items", []):
            title = item.get("title", "")
            film_year = pending_film_year(item, sections, today)
            touched = False
            # A pending entry's date came with its link: it is the album's.
            # A link a maintainer vouched for stays.
            if item.get("links") and not item.get("linkOverrides") and not release_fits_pending_film(build.extract_year(item.get("date")), film_year, today):
                print(f"  unlink ({subsection['id']}): {title} — album from {item.get('date')} "
                      f"does not fit {film_year or 'TBA'}", file=sys.stderr)
                item.pop("links")
                item.pop("date", None)
                touched = True
            singles = item.get("singles") or []
            kept = [s for s in singles if release_fits_pending_film(build.extract_year(s.get("date")), film_year, today)]
            for single in singles:
                if single not in kept:
                    print(f"  drop single ({subsection['id']}): {title} — {single.get('title', '')} "
                          f"({single.get('date')}) does not fit {film_year or 'TBA'}", file=sys.stderr)
            if len(kept) != len(singles):
                if kept:
                    item["singles"] = kept
                else:
                    item.pop("singles")
                touched = True
            changed += touched
    if changed and not dry_run:
        path.write_text(json.dumps(category, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return changed


def version_languages(language_text):
    """Source-JSON language labels for a Wikipedia language cell."""
    labels = []
    for part in LANGUAGE_SPLIT_PATTERN.split(language_text or ""):
        key = normalize_search_text(part)
        if not key:
            continue
        label = LANGUAGE_LABELS.get(key, "Other")
        if label not in labels:
            labels.append(label)
    return labels or ["Other"]


def wikipedia_url(article=""):
    if article:
        return f"https://en.wikipedia.org/wiki/{urllib.parse.quote(article.replace(' ', '_'), safe='()_,:!')}"
    return WIKIPEDIA_PAGE_URL


def entry_note(entry, base=AUTO_NOTE):
    parts = []
    if entry.get("director"):
        parts.append(f"Dir. {entry['director']}")
    language = entry.get("language", "")
    if language and all(LANGUAGE_LABELS.get(normalize_search_text(part)) is None
                        for part in LANGUAGE_SPLIT_PATTERN.split(language) if part):
        parts.append(language)
    if entry.get("notes"):
        parts.append(entry["notes"])
    if base:
        parts.append(base)
    return " · ".join(parts)


def matrix_row_for(entry, sections):
    """The "Original soundtracks" row for a film: its title per language."""
    year = entry.get("year")
    for section in sections:
        if section.get("kind") != "film-versions":
            continue
        for row in section.get("entries", []):
            if year and row.get("year") and abs(int(year) - int(row["year"])) > 1:
                continue
            if any(
                titles_match(name, version.get("title", ""), fuzzy=False)
                for name in entry_names(entry)
                for version in row.get("versions", [])
            ):
                return row
    return None


def film_versions(entry, sections=()):
    """Language versions for a film: one per language Wikipedia lists a
    soundtrack title for, falling back to the film's own language."""
    versions = []
    seen = set()

    def add(language, title, article=""):
        key = (language, slugify(title))
        if title and key not in seen:
            seen.add(key)
            versions.append({"language": language, "title": title, "sources": [wikipedia_url(article)]})

    row = matrix_row_for(entry, sections)
    if row:
        for version in row.get("versions", []):
            language = LANGUAGE_LABELS.get(normalize_search_text(version.get("language", "")), "Other")
            add(language, version["title"], version.get("article", ""))
    if not versions:
        for language in version_languages(entry.get("language", "")):
            add(language, entry["title"], entry.get("article", ""))
    return versions


def film_item(entry, sections=(), note=None):
    """A Films entry (one version per language) for a released film."""
    return {
        "type": "film",
        "year": entry["year"],
        "note": entry_note(entry) if note is None else note,
        "versions": film_versions(entry, sections),
    }


def forthcoming_item(entry):
    """A Forthcoming entry for a film that has not released yet."""
    item = {
        "type": "work",
        "title": entry["title"],
        "note": entry_note(entry),
        "sources": [wikipedia_url(entry.get("article", ""))],
    }
    if entry.get("year"):
        item["year"] = entry["year"]
    return item


def graduated_film_item(entry, pending_item, sections=()):
    """A Films entry for a film that was waiting in a pending subsection.
    Whatever the pending entry already carried (a pre-release single's
    links, its citations, a hand-written note) moves onto the film's first
    language version. Its date does not: that is the single's date, and the
    film's own release date is filled in by backfill_release_dates."""
    note = " · ".join(part for part in (pending_item.get("note", ""), GRADUATED_NOTE) if part)
    item = film_item(entry, sections, note=note)
    first = item["versions"][0]
    if pending_item.get("links"):
        first["links"] = dict(pending_item["links"])
    if pending_item.get("linkOverrides"):
        first["linkOverrides"] = list(pending_item["linkOverrides"])
    for source in pending_item.get("sources", []):
        if source not in first["sources"]:
            first["sources"].append(source)
    item.update({key: pending_item[key] for key in ("aliases", "singles") if pending_item.get(key)})
    return item


def is_released(entry, section, today=None):
    """Decade-table rows are released films unless their year is still in
    the future; everything in the Upcoming table is unreleased."""
    today = today or date.today()
    if section.get("kind") != "film":
        return False
    year = entry.get("year")
    return bool(year) and int(year) <= today.year


def plan_changes(sections, categories, min_year=None, today=None):
    """Decide what the curated data is missing. Returns a dict with:

    graduations  [(pendingTitle, pendingSubsectionId, entry)] — films parked
                 under Forthcoming / Announced / No Updates that Wikipedia
                 now lists as released; they move to Films, where the
                 provider backfills look for their albums.
    films        [entry] — released films with no curated entry at all.
    forthcoming  [entry] — unreleased films with no curated entry at all.
    review       [entry] — unmatched released films older than ``min_year``.
                 These are reported rather than added: for decades-old
                 titles a spelling the matcher missed is far likelier than a
                 film the archive never had.
    """
    today = today or date.today()
    if min_year is None:
        min_year = today.year - 1
    titles = curated_titles(categories)
    plan = {"graduations": [], "films": [], "forthcoming": [], "review": []}
    planned = []  # titles queued this run, so a row listed twice is added once
    for section in sections:
        kind = section.get("kind")
        if kind not in {"film", "film-upcoming"}:
            continue
        for entry in section.get("entries", []):
            if any(titles_match(entry["title"], title) for title in planned):
                continue
            upcoming = not is_released(entry, section, today)
            match = find_curated(entry, titles, upcoming=upcoming)
            if match and (upcoming or not is_pending_subsection(match[2], match[3])):
                continue
            if match:
                plan["graduations"].append((match[0], match[3], entry))
            elif upcoming:
                plan["forthcoming"].append(entry)
            elif entry["year"] >= min_year:
                plan["films"].append(entry)
            else:
                plan["review"].append(entry)
                continue
            planned.append(entry["title"])
    return plan


def apply_plan(plan, sections, source_dir=SOURCE_DIR, dry_run=False):
    """Write a plan into the films source file. Returns the number of source
    entries added or moved."""
    path, category = build.find_source_category(source_dir, FILMS_CATEGORY_ID)
    if not path or not category:
        print("Wikipedia sync: films source category not found.", file=sys.stderr)
        return 0
    subsections = {s.get("id"): s for s in category.get("subsections", [])}
    films_main = subsections.get(FILMS_MAIN_SUBSECTION_ID)
    forthcoming = subsections.get(FORTHCOMING_SUBSECTION_ID)
    if films_main is None or forthcoming is None:
        print("Wikipedia sync: films source is missing the Films or Forthcoming subsection.", file=sys.stderr)
        return 0

    changed = 0
    for pending_title, subsection_id, entry in plan["graduations"]:
        pending = subsections.get(subsection_id, {})
        item = next((i for i in pending.get("items", []) if i.get("title") == pending_title), None)
        if item is None:
            print(f"  WARNING: {pending_title!r} not found in {subsection_id}; skipped", file=sys.stderr)
            continue
        print(
            f"  release ({subsection_id} -> {FILMS_MAIN_SUBSECTION_ID}): "
            f"{pending_title} -> {entry['title']} ({entry['year']})",
            file=sys.stderr,
        )
        pending["items"] = [other for other in pending["items"] if other is not item]
        insert_film(films_main["items"], graduated_film_item(entry, item, sections))
        changed += 1
    for entry in plan["films"]:
        print(f"  + [{FILMS_MAIN_SUBSECTION_ID}] {entry['title']} ({entry['year']})", file=sys.stderr)
        insert_film(films_main["items"], film_item(entry, sections))
        changed += 1
    for entry in plan["forthcoming"]:
        year = entry.get("year") or entry.get("yearText") or "?"
        print(f"  + [{FORTHCOMING_SUBSECTION_ID}] {entry['title']} ({year})", file=sys.stderr)
        forthcoming["items"].append(forthcoming_item(entry))
        changed += 1

    if changed and not dry_run:
        path.write_text(json.dumps(category, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return changed


def insert_film(items, item):
    """Insert a film where its year belongs. The Films list is kept in
    chronological order in the source file; the site re-sorts by exact
    release date when rendering."""
    year = int(item.get("year") or 0)
    index = len(items)
    while index > 0 and int(items[index - 1].get("year") or 0) > year:
        index -= 1
    items.insert(index, item)


def release_date_targets(sections, category, today=None):
    """[(target, page, entry, linked)] for curated films that have no release
    date but do have a Wikipedia row to look one up from. ``target`` is the
    source dict that receives the date: a Films version or a Forthcoming
    item."""
    subsections = {s.get("id"): s for s in category.get("subsections", [])}
    undated = []
    for item in subsections.get(FILMS_MAIN_SUBSECTION_ID, {}).get("items", []):
        for version in item.get("versions", []):
            # A score or dialogues album has its own release day, not the film's.
            if not version.get("date") and not build.version_kind(version.get("title", "")):
                undated.append((version, version.get("title", ""), item.get("year")))
    for item in subsections.get(FORTHCOMING_SUBSECTION_ID, {}).get("items", []):
        if not item.get("date"):
            undated.append((item, item.get("title", ""), None))

    targets = []
    for target, title, year in undated:
        for section in sections:
            if section.get("kind") not in {"film", "film-upcoming"}:
                continue
            entry = next(
                (
                    entry for entry in section.get("entries", [])
                    if not (year and entry.get("year") and abs(int(year) - int(entry["year"])) > 2)
                    and any(titles_match(name, title) for name in entry_names(entry))
                ),
                None,
            )
            if entry:
                linked = bool(entry.get("article"))
                targets.append((target, entry.get("article") or entry["title"], entry, linked))
                break
    return targets


def release_date_plausible(release_date, entry, linked):
    """Guard against a same-named article: the date must agree with the year
    in the discography table. A row without an article link is looked up by
    its bare title, so it must state a year and match it exactly."""
    year = int(release_date[-4:])
    if not entry.get("year"):
        return linked
    return abs(year - int(entry["year"])) <= (1 if linked else 0)


def backfill_release_dates(sections, source_dir=SOURCE_DIR, dry_run=False, fetch=fetch_release_dates):
    """Fill missing release dates on Films and Forthcoming entries from the
    film's own Wikipedia article, so the site can order them by release day
    instead of dropping them to the bottom of their year. Existing dates are
    never changed. Returns the number of dates set."""
    path, category = build.find_source_category(source_dir, FILMS_CATEGORY_ID)
    if not path or not category:
        return 0
    targets = release_date_targets(sections, category)
    if not targets:
        return 0
    dates = fetch([page for _, page, _, _ in targets])
    written = 0
    for target, page, entry, linked in targets:
        release_date = dates.get(page, "")
        if not release_date or not release_date_plausible(release_date, entry, linked):
            continue
        print(f"  release date {release_date}: {target.get('title', '')}", file=sys.stderr)
        target["date"] = release_date
        written += 1
    if written and not dry_run:
        path.write_text(json.dumps(category, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wikipedia sync: set {written} of {len(targets)} missing release dates.", file=sys.stderr)
    return written


def sync(html, revid, dry_run=False, extract_only=False, min_year=None, today=None,
         snapshot_path=SNAPSHOT_PATH, source_dir=SOURCE_DIR, fetch_dates=True):
    """Extract, snapshot and reconcile. Returns the number of source entries
    added or moved."""
    sections = extract_discography(html)
    film_count = sum(len(s["entries"]) for s in sections if s["kind"] in {"film", "film-upcoming"})
    total = sum(len(s["entries"]) for s in sections)
    print(
        f"Wikipedia: extracted {total} entries in {len(sections)} sections "
        f"({film_count} film scores) at revision {revid}.",
        file=sys.stderr,
    )
    if not film_count:
        # A layout change must never be mistaken for "the discography is empty".
        raise RuntimeError("no film-score tables found; the article layout may have changed")

    previous = load_snapshot(snapshot_path)
    if previous:
        before, after = entry_keys(previous.get("sections", [])), entry_keys(sections)
        print(
            f"Wikipedia: {len(after - before)} new and {len(before - after)} removed entries since the last snapshot.",
            file=sys.stderr,
        )
        for section_id, title, year in sorted(after - before, key=str):
            print(f"  new on Wikipedia: {title} ({year or 'TBA'}) [{section_id}]", file=sys.stderr)
    snapshot = build_snapshot(sections, revid, previous)
    if not dry_run and snapshot is not previous:
        save_snapshot(snapshot, snapshot_path)

    if extract_only:
        return 0

    plan = plan_changes(sections, build.load_source_categories(), min_year=min_year, today=today)
    for entry in plan["review"]:
        print(
            f"  unmatched older film (not auto-added): {entry['title']} "
            f"({entry.get('year')}, {entry.get('language', '?')})",
            file=sys.stderr,
        )
    changed = apply_plan(plan, sections, source_dir=source_dir, dry_run=dry_run)
    changed += drop_mismatched_pending_links(sections, source_dir=source_dir, dry_run=dry_run, today=today)
    if fetch_dates and not dry_run:
        try:
            changed += backfill_release_dates(sections, source_dir=source_dir)
        except OSError as exc:
            print(f"  WARNING: release date lookup failed: {exc}", file=sys.stderr)
    print(
        f"Wikipedia sync: {'would change' if dry_run else 'changed'} {changed} source entries "
        f"({len(plan['graduations'])} released from pending, {len(plan['films'])} new films, "
        f"{len(plan['forthcoming'])} new forthcoming); {len(plan['review'])} older films need manual review.",
        file=sys.stderr,
    )
    return changed


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="Report what would change without writing files")
    parser.add_argument("--extract-only", action="store_true",
                        help="Only refresh data/cache/wikipedia-discography.json; do not touch data/source")
    parser.add_argument("--min-year", type=int, default=None,
                        help="Oldest release year to auto-add to Films (default: last year)")
    parser.add_argument("--html-file", type=Path, default=None,
                        help="Parse saved article HTML instead of fetching from Wikipedia")
    args = parser.parse_args()

    if args.html_file:
        html, revid = args.html_file.read_text(encoding="utf-8"), None
    else:
        html, revid = fetch_article()
    sync(html, revid, dry_run=args.dry_run, extract_only=args.extract_only, min_year=args.min_year,
         fetch_dates=not args.html_file)
    return 0


if __name__ == "__main__":
    sys.exit(main())
