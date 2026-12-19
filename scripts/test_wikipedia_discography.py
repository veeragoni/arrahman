#!/usr/bin/env python3
"""Unit tests for Wikipedia discography extraction and reconciliation."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

import wikipedia_discography as wiki

TODAY = date(2026, 11, 28)

ARTICLE_HTML = """
<div class="mw-heading mw-heading2"><h2 id="Original_scores">Original scores</h2></div>
<div class="mw-heading mw-heading3"><h3 id="2020s">2020s</h3></div>
<table class="wikitable sortable">
<caption><span class="sr-only">List of film credits</span></caption>
<tbody>
<tr><th>Year</th><th>Title</th><th>Director</th><th>Language</th><th class="unsortable">Notes</th></tr>
<tr><td rowspan="2">2025</td>
  <td><i><a href="/wiki/Thug_Life_(2025_film)" title="Thug Life">Thug Life</a></i></td>
  <td><a href="/wiki/Mani_Ratnam">Mani Ratnam</a></td><td>Tamil</td>
  <td><sup class="reference"><a href="#cite_note-1">[1]</a></sup></td></tr>
<tr><td><i><a href="/wiki/Ufff_Yeh_Siyapaa">Ufff Yeh Siyapaa</a></i></td><td>G. Ashok</td>
  <td><a href="/wiki/Sound_film">Sound</a></td><td></td></tr>
<tr><td rowspan="3&quot;">2026</td>
  <td><i><a href="/wiki/Peddi">Peddi</a></i></td><td>Buchi Babu Sana</td><td>Telugu</td><td></td></tr>
<tr><td><i><a href="/wiki/Batwara_1947">Batwara 1947</a></i></td><td>Rajkumar Santoshi</td>
  <td rowspan="2">Hindi</td><td></td></tr>
<tr><td><i>Ramayana: Part 1</i></td><td>Nitesh Tiwari</td>
  <td>Composed with <a href="/wiki/Hans_Zimmer">Hans Zimmer</a><sup class="reference">[2]</sup></td></tr>
</tbody></table>
<div class="mw-heading mw-heading3"><h3 id="Upcoming">Upcoming</h3></div>
<table class="wikitable">
<tbody>
<tr><th>Year</th><th>Title</th><th>Director</th><th>Language</th><th>Notes</th></tr>
<tr><td>2027</td><td><i><a href="/wiki/Inji_Vellam">Inji Vellam</a></i></td><td>Mani Ratnam</td><td>Tamil</td><td>Post-Production</td></tr>
<tr><td rowspan="2">TBA</td><td><i>Moon Walk</i></td><td>Manoj N. S</td><td>Tamil</td><td>Completed</td></tr>
<tr><td><i>Genie</i></td><td>Arjunan Jr.</td><td>Tamil</td><td>Delayed</td></tr>
</tbody></table>
<div class="mw-heading mw-heading2"><h2 id="Original_soundtracks">Original soundtracks</h2></div>
<table class="wikitable">
<tbody>
<tr><th>Year</th><th>Tamil</th><th>Hindi</th><th>English</th><th>Other languages</th></tr>
<tr><td>1993</td><td><a href="/wiki/Kizhakku_Cheemayile">Kizhakku Cheemayile</a></td><td></td><td></td>
  <td><a href="/wiki/Palnati_Pourusham">Palnati Pourusham</a> (1994) (Telugu) ♦</td></tr>
<tr><td>2026</td><td></td><td><a href="/wiki/Batwara_1947">Batwara 1947</a></td><td></td><td></td></tr>
</tbody></table>
<div class="mw-heading mw-heading2"><h2 id="Singles">Singles</h2></div>
<table class="wikitable">
<tbody>
<tr><th>Year</th><th>Title</th><th>Notes</th></tr>
<tr><td>2026</td><td>"Aamaasee"</td><td>Netflix</td></tr>
</tbody></table>
<table class="navbox wikitable-not"><tbody><tr><th>Year</th><th>Title</th></tr><tr><td>1</td><td>x</td></tr></tbody></table>
"""


def films_category(main=(), forthcoming=(), announced=()):
    return {
        "id": "films",
        "num": "01",
        "title": "Film Compositions",
        "subsections": [
            {"id": "films-main", "num": "1", "title": "Films", "type": "films", "items": list(main)},
            {"id": "forthcoming", "num": "8", "title": "Forthcoming", "type": "list", "items": list(forthcoming)},
            {"id": "announced", "num": "9", "title": "Announced", "type": "list", "items": list(announced)},
        ],
    }


def film(title, year, language="Tamil"):
    return {"type": "film", "year": year, "versions": [{"language": language, "title": title}]}


def normalized(category):
    """Shape a raw source category like build.load_source_categories()."""
    return [{
        "id": category["id"],
        "title": category["title"],
        "subsections": [
            {**subsection, "providers": wiki.build.DEFAULT_PROVIDERS}
            for subsection in category["subsections"]
        ],
    }]


class ExtractionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.sections = {section["id"]: section for section in wiki.extract_discography(ARTICLE_HTML)}

    def test_sections_are_named_and_classified(self) -> None:
        self.assertEqual(
            {key: section["kind"] for key, section in self.sections.items()},
            {
                "original-scores/2020s": "film",
                "original-scores/upcoming": "film-upcoming",
                "original-soundtracks": "film-versions",
                "singles": "other",
            },
        )

    def test_rowspans_are_expanded(self) -> None:
        entries = self.sections["original-scores/2020s"]["entries"]
        self.assertEqual([entry["year"] for entry in entries], [2025, 2025, 2026, 2026, 2026])
        self.assertEqual(entries[3]["language"], "Hindi")
        self.assertEqual(entries[4]["language"], "Hindi")

    def test_malformed_rowspan_uses_leading_digits(self) -> None:
        # rowspan="3&quot;" is a real typo in the article.
        entries = self.sections["original-scores/2020s"]["entries"]
        self.assertEqual(entries[4]["title"], "Ramayana: Part 1")
        self.assertEqual(entries[4]["director"], "Nitesh Tiwari")

    def test_footnotes_are_dropped_and_links_kept(self) -> None:
        entries = self.sections["original-scores/2020s"]["entries"]
        self.assertEqual(entries[0], {
            "year": 2025,
            "title": "Thug Life",
            "article": "Thug_Life_(2025_film)",
            "director": "Mani Ratnam",
            "language": "Tamil",
        })
        self.assertEqual(entries[4]["notes"], "Composed with Hans Zimmer")
        self.assertNotIn("article", entries[4])

    def test_non_numeric_year_is_kept_as_text(self) -> None:
        upcoming = self.sections["original-scores/upcoming"]["entries"]
        self.assertEqual(upcoming[0]["year"], 2027)
        self.assertNotIn("year", upcoming[1])
        self.assertEqual(upcoming[2]["yearText"], "TBA")

    def test_language_matrix_becomes_versions(self) -> None:
        rows = self.sections["original-soundtracks"]["entries"]
        self.assertEqual(rows[0]["versions"], [
            {"language": "Tamil", "title": "Kizhakku Cheemayile", "article": "Kizhakku_Cheemayile"},
            {"language": "Telugu", "title": "Palnati Pourusham", "article": "Palnati_Pourusham"},
        ])

    def test_quoted_song_titles_are_unquoted(self) -> None:
        self.assertEqual(self.sections["singles"]["entries"][0]["title"], "Aamaasee")

    def test_short_row_after_broken_year_rowspan_inherits_year(self) -> None:
        html = """
        <h2>Original scores</h2><h3>2020s</h3>
        <table class="wikitable"><tbody>
        <tr><th>Year</th><th>Title</th><th>Director</th><th>Language</th></tr>
        <tr><td>2022</td><td>Heropanti 2</td><td>Ahmed Khan</td><td>Hindi</td></tr>
        <tr><td>Iravin Nizhal</td><td>R. Parthiban</td><td>Tamil</td></tr>
        </tbody></table>"""
        entries = wiki.extract_discography(html)[0]["entries"]
        self.assertEqual(entries[1], {
            "year": 2022, "title": "Iravin Nizhal", "director": "R. Parthiban", "language": "Tamil",
        })


class TitleMatchTests(unittest.TestCase):
    def assertMatch(self, left, right) -> None:
        self.assertTrue(wiki.titles_match(left, right), f"{left!r} should match {right!r}")

    def assertNoMatch(self, left, right) -> None:
        self.assertFalse(wiki.titles_match(left, right), f"{left!r} should not match {right!r}")

    def test_transliteration_variants_match(self) -> None:
        self.assertMatch("Pudhiya Mugam", "Puthiya Mugam")
        self.assertMatch("Ufff Yeh Siyapaa", "Uff Yeh Siyapaa")
        self.assertMatch("Yuva", "Yuvaa")

    def test_spacing_qualifiers_subtitles_and_aliases_match(self) -> None:
        self.assertMatch("Moon Walk", "MoonWalk")
        self.assertMatch("Genie", "Genie (Single)")
        self.assertMatch("Nayak: The Real Hero", "Nayak")
        self.assertMatch("Varalaru", "Varalaru/ God Father")
        self.assertMatch("Gandhi", "Gandhi — Web Series")
        self.assertMatch("Aadujeevitham", "Aadujeevitham-The Goat Life")
        self.assertMatch("Shikara", "Shikara (Background Score)")

    def test_sequel_numbering_is_unified(self) -> None:
        self.assertMatch("Ponniyin Selvan: I", "Ponniyin Selvan Part 1")
        self.assertMatch("Ramayana: Part 1", "Ramayana 1")

    def test_different_sequels_and_works_do_not_match(self) -> None:
        self.assertNoMatch("Ponniyin Selvan: I", "Ponniyin Selvan Part 2")
        self.assertNoMatch("Ramayana: Part 1", "Ramayana (Introduction)")
        self.assertNoMatch("Ramayana: Part 1", "Ramayana 2")
        self.assertNoMatch("Gandhi", "Gandhi Talks")
        self.assertNoMatch("Roja", "Raja")


class PlanTests(unittest.TestCase):
    def setUp(self) -> None:
        self.sections = wiki.extract_discography(ARTICLE_HTML)

    def plan(self, category, **kwargs):
        return wiki.plan_changes(self.sections, normalized(category), today=TODAY, **kwargs)

    def test_released_film_leaves_forthcoming(self) -> None:
        category = films_category(
            main=[film("Thug Life", 2025), film("Uff Yeh Siyapaa", 2025, "Hindi"), film("Peddi", 2026, "Telugu"),
                  film("MoonWalk", 2026), film("Genie (Single)", 2025)],
            forthcoming=[
                {"type": "work", "title": "Batwara 1947"},
                {"type": "work", "title": "Ramayana 1"},
                {"type": "work", "title": "Inji Vellam"},
            ],
        )
        plan = self.plan(category)
        self.assertEqual(
            [(title, subsection, entry["title"]) for title, subsection, entry in plan["graduations"]],
            [("Batwara 1947", "forthcoming", "Batwara 1947"), ("Ramayana 1", "forthcoming", "Ramayana: Part 1")],
        )
        self.assertEqual(plan["films"], [])
        self.assertEqual(plan["forthcoming"], [])
        self.assertEqual(plan["review"], [])

    def test_unknown_films_are_added_by_release_state(self) -> None:
        plan = self.plan(films_category(main=[film("Peddi", 2026, "Telugu")]), min_year=2026)
        self.assertEqual([entry["title"] for entry in plan["films"]], ["Batwara 1947", "Ramayana: Part 1"])
        self.assertEqual([entry["title"] for entry in plan["forthcoming"]], ["Inji Vellam", "Moon Walk", "Genie"])
        # Older than min_year: reported, never auto-added.
        self.assertEqual([entry["title"] for entry in plan["review"]], ["Thug Life", "Ufff Yeh Siyapaa"])

    def test_future_year_in_decade_table_counts_as_unreleased(self) -> None:
        plan = wiki.plan_changes(
            self.sections, normalized(films_category(main=[film("Thug Life", 2025)])),
            today=date(2025, 12, 1), min_year=2024,
        )
        self.assertIn("Batwara 1947", [entry["title"] for entry in plan["forthcoming"]])
        self.assertNotIn("Batwara 1947", [entry["title"] for entry in plan["films"]])

    def test_curated_film_wins_over_pending_duplicate(self) -> None:
        category = films_category(
            main=[film("Batwara 1947", 2026, "Hindi")],
            forthcoming=[{"type": "work", "title": "Batwara 1947"}],
        )
        self.assertEqual(self.plan(category, min_year=2027)["graduations"], [])


class ApplyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.sections = wiki.extract_discography(ARTICLE_HTML)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.source_dir = Path(self.tmp.name)

    def write(self, category) -> Path:
        path = self.source_dir / "01-films.json"
        path.write_text(json.dumps(category), encoding="utf-8")
        return path

    def test_graduation_moves_item_and_keeps_its_links(self) -> None:
        links = {"spotify": "https://open.spotify.com/album/single123"}
        category = films_category(
            main=[film("Thug Life", 2025), film("Uff Yeh Siyapaa", 2025), film("Peddi", 2026),
                  film("MoonWalk", 2026), film("Genie", 2025)],
            forthcoming=[
                {"type": "work", "title": "Batwara 1947", "links": links, "date": "22-07-2026",
                 "sources": ["https://example.com/batwara"]},
                {"type": "work", "title": "Ramayana 1", "note": "Nitesh Tiwari"},
                {"type": "work", "title": "Inji Vellam"},
            ],
        )
        path = self.write(category)
        plan = wiki.plan_changes(self.sections, normalized(category), today=TODAY)
        self.assertEqual(wiki.apply_plan(plan, self.sections, source_dir=self.source_dir), 2)

        saved = json.loads(path.read_text(encoding="utf-8"))
        main, forthcoming, _ = (subsection["items"] for subsection in saved["subsections"])
        self.assertEqual([item["title"] for item in forthcoming], ["Inji Vellam"])
        batwara, ramayana = main[-2:]
        self.assertEqual(batwara["year"], 2026)
        self.assertEqual(batwara["versions"], [{
            "language": "Hindi",
            "title": "Batwara 1947",
            "sources": ["https://en.wikipedia.org/wiki/Batwara_1947", "https://example.com/batwara"],
            "links": links,
        }])
        self.assertEqual(ramayana["versions"][0]["title"], "Ramayana: Part 1")
        self.assertEqual(ramayana["note"], "Nitesh Tiwari · Listed as released on Wikipedia")

    def test_second_run_is_a_no_op(self) -> None:
        category = films_category(main=[film("Peddi", 2026)])
        path = self.write(category)
        plan = wiki.plan_changes(self.sections, normalized(category), today=TODAY, min_year=2025)
        self.assertEqual(wiki.apply_plan(plan, self.sections, source_dir=self.source_dir), 7)

        saved = json.loads(path.read_text(encoding="utf-8"))
        again = wiki.plan_changes(self.sections, normalized(saved), today=TODAY, min_year=2025)
        self.assertEqual({key: len(value) for key, value in again.items()},
                         {"graduations": 0, "films": 0, "forthcoming": 0, "review": 0})

    def test_dry_run_writes_nothing(self) -> None:
        category = films_category(main=[film("Peddi", 2026)])
        path = self.write(category)
        before = path.read_text(encoding="utf-8")
        plan = wiki.plan_changes(self.sections, normalized(category), today=TODAY, min_year=2025)
        self.assertEqual(wiki.apply_plan(plan, self.sections, source_dir=self.source_dir, dry_run=True), 7)
        self.assertEqual(path.read_text(encoding="utf-8"), before)

    def test_added_film_uses_matrix_languages(self) -> None:
        entry = {"year": 1993, "title": "Kizhakku Cheemayile", "language": "Tamil"}
        item = wiki.film_item(entry, self.sections)
        self.assertEqual(
            [(version["language"], version["title"]) for version in item["versions"]],
            [("Tamil", "Kizhakku Cheemayile"), ("Telugu", "Palnati Pourusham")],
        )

    def test_any_real_language_keeps_its_name(self) -> None:
        entry = {"year": 2026, "title": "Baab", "director": "Nayla Al Khaja", "language": "Arabic"}
        item = wiki.film_item(entry)
        self.assertEqual(item["versions"][0]["language"], "Arabic")
        self.assertEqual(item["note"], "Dir. Nayla Al Khaja · Auto-added from Wikipedia discography")
        self.assertEqual(wiki.version_languages("Marathi / English"), ["Marathi", "English"])

    def test_unrecognised_language_is_filed_as_other_and_noted(self) -> None:
        entry = {"year": 1987, "title": "Pushpaka Vimana", "language": "Sound"}
        item = wiki.film_item(entry)
        self.assertEqual(item["versions"][0]["language"], "Other")
        self.assertEqual(item["note"], "Sound · Auto-added from Wikipedia discography")


class ReleaseDateTests(unittest.TestCase):
    def test_latest_complete_date_is_the_general_release(self) -> None:
        parse = wiki.parse_film_release_date
        self.assertEqual(parse("| released = {{Film date|df=y|2026|08|14}}\n| runtime = 145"), "14-08-2026")
        self.assertEqual(
            parse("| released = {{Film date|2026|10|27|[[Academy Museum]]|2026|11|05|India|df=yes}}\n"),
            "05-11-2026",
        )
        self.assertEqual(parse("| released = {{film date|df=y|2021|10|09|BIFF}}"), "09-10-2021")

    def test_missing_or_partial_dates_yield_nothing(self) -> None:
        parse = wiki.parse_film_release_date
        self.assertEqual(parse("| released = {{Film date|2027}}\n| runtime ="), "")
        self.assertEqual(parse("| released = \n| runtime = {{Film date|2026|1|2}}"), "")
        self.assertEqual(parse("no infobox here"), "")

    def backfill(self, category, dates):
        sections = wiki.extract_discography(ARTICLE_HTML)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "01-films.json"
            path.write_text(json.dumps(category), encoding="utf-8")
            requested = []

            def fetch(pages):
                requested.extend(pages)
                return dates

            written = wiki.backfill_release_dates(sections, source_dir=Path(tmp), fetch=fetch)
            return written, requested, json.loads(path.read_text(encoding="utf-8"))

    def test_fills_only_missing_dates(self) -> None:
        peddi = film("Peddi", 2026, "Telugu")
        peddi["versions"][0]["date"] = "04-06-2026"
        category = films_category(
            main=[peddi, film("Batwara 1947", 2026, "Hindi"), film("Ramayana: Part 1", 2026, "Hindi")],
            forthcoming=[{"type": "work", "title": "Inji Vellam"}, {"type": "work", "title": "Unknown Project"}],
        )
        written, requested, saved = self.backfill(category, {
            "Batwara_1947": "14-08-2026", "Ramayana: Part 1": "05-11-2026", "Inji_Vellam": "29-01-2027",
        })
        self.assertEqual(written, 3)
        self.assertEqual(requested, ["Batwara_1947", "Ramayana: Part 1", "Inji_Vellam"])
        main, forthcoming, _ = (subsection["items"] for subsection in saved["subsections"])
        self.assertEqual([item["versions"][0]["date"] for item in main], ["04-06-2026", "14-08-2026", "05-11-2026"])
        self.assertEqual(forthcoming[0]["date"], "29-01-2027")
        self.assertNotIn("date", forthcoming[1])

    def test_rejects_a_date_from_a_same_named_article(self) -> None:
        category = films_category(
            main=[film("Batwara 1947", 2026, "Hindi"), film("Ramayana: Part 1", 2026, "Hindi")],
            forthcoming=[{"type": "work", "title": "Genie"}],
        )
        written, _, _ = self.backfill(category, {
            "Batwara_1947": "01-01-2020",      # linked article, but years disagree
            "Ramayana: Part 1": "05-11-2025",  # unlinked row must match its year exactly
            "Genie": "01-01-1999",             # unlinked row with no year at all
        })
        self.assertEqual(written, 0)

    def test_new_film_is_inserted_in_year_order(self) -> None:
        items = [film("A", 2020), film("B", 2021), film("C", 2026)]
        wiki.insert_film(items, film("No Land's Man", 2021))
        wiki.insert_film(items, film("Newest", 2026))
        self.assertEqual([item["versions"][0]["title"] for item in items], ["A", "B", "No Land's Man", "C", "Newest"])


class SnapshotTests(unittest.TestCase):
    def test_revision_only_advances_when_data_changes(self) -> None:
        sections = wiki.extract_discography(ARTICLE_HTML)
        first = wiki.build_snapshot(sections, 100)
        self.assertEqual(first["revisionId"], 100)
        self.assertIs(wiki.build_snapshot(sections, 101, first), first)

        changed = json.loads(json.dumps(sections))
        changed[0]["entries"].append({"year": 2026, "title": "New Film"})
        self.assertEqual(wiki.build_snapshot(changed, 102, first)["revisionId"], 102)

    def test_a_pending_films_link_chosen_by_a_maintainer_stays(self) -> None:
        links = {"spotify": "https://open.spotify.com/album/old"}
        category = films_category(forthcoming=[
            {"type": "work", "title": "Dilkashi", "links": links, "linkOverrides": ["spotify"], "date": "06-10-2024"}])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "01-films.json"
            path.write_text(json.dumps(category), encoding="utf-8")
            wiki.drop_mismatched_pending_links(source_dir=Path(tmp), today=date(2026, 12, 14))
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), category)

    def test_pending_films_lose_releases_from_the_wrong_year(self) -> None:
        today = date(2026, 12, 14)
        fits = wiki.release_fits_pending_film
        self.assertTrue(fits(2026, 2027, today))      # Inji Vellam's singles
        self.assertFalse(fits(2024, 2026, today))
        self.assertTrue(fits(2025, None, today))      # TBA: due now or later
        self.assertFalse(fits(2024, None, today))
        self.assertTrue(fits(None, None, today))

        old = {"spotify": "https://open.spotify.com/album/old"}
        new = {"spotify": "https://open.spotify.com/album/new"}
        category = films_category(
            forthcoming=[
                {"type": "work", "title": "Dilkashi", "links": old, "date": "06-10-2024"},
                {"type": "work", "title": "Inji Vellam", "year": 2027, "links": new, "date": "29-01-2027",
                 "singles": [{"title": "Aachi Aachi", "date": "25-11-2026", "links": new},
                             {"title": "Old Song", "date": "01-01-2020", "links": old}]},
            ],
            announced=[{"type": "work", "title": "Slumdog Millionaire [Sequel]", "links": old, "date": "12-01-2009"}],
        )
        sections = [{"kind": "film", "entries": [{"year": 2008, "title": "Slumdog Millionaire"}]}]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "01-films.json"
            path.write_text(json.dumps(category), encoding="utf-8")
            self.assertEqual(wiki.drop_mismatched_pending_links(sections, source_dir=Path(tmp), today=today), 3)
            saved = json.loads(path.read_text(encoding="utf-8"))
        dilkashi, inji = saved["subsections"][1]["items"]
        self.assertNotIn("links", dilkashi)
        self.assertNotIn("date", dilkashi)
        self.assertEqual(inji["links"], new)
        self.assertEqual([s["title"] for s in inji["singles"]], ["Aachi Aachi"])
        self.assertNotIn("links", saved["subsections"][2]["items"][0])

    def test_sync_refuses_an_article_without_film_tables(self) -> None:
        with self.assertRaises(RuntimeError):
            wiki.sync("<h2>Original scores</h2><p>nothing here</p>", 1, dry_run=True, fetch_dates=False)


if __name__ == "__main__":
    unittest.main()
