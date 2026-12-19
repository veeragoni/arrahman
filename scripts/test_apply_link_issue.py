#!/usr/bin/env python3
"""Unit tests for applying link-suggestion issues to the source data."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import apply_link_issue
import build

ISSUE_BODY = """### Entry

Gandhi Talks

### Language

Telugu

### Section

Film Compositions / Films

### Release date

_No response_

### Spotify link

https://open.spotify.com/intl-en/album/4EwNouPLy2CIcrDovEsoBx?si=abc123

### Apple Music link

_No response_

### YouTube Music link

_No response_

### YouTube link

Here you go: https://www.youtube.com/watch?v=FtpOCFGn2QU&si=xyz.

### Source or notes

From the label's channel.
"""

FILMS = {
    "id": "films", "num": "01", "title": "Film Compositions",
    "subsections": [{
        "id": "films-main", "num": "1", "title": "Films", "type": "films",
        "items": [
            {"type": "film", "year": 2026, "versions": [
                {"language": "Tamil", "title": "Gandhi Talks",
                 "links": {"spotify": "https://open.spotify.com/album/tamil111"}},
                {"language": "Telugu", "title": "Gandhi Talks"},
            ]},
            {"type": "film", "year": 1992, "versions": [{"language": "Tamil", "title": "Roja"}]},
        ],
    }],
}
ADS = {
    "id": "ads", "num": "03", "title": "Advertisements & Ringtones", "providers": ["youtube"],
    "subsections": [{"id": "ads-post", "num": "1", "title": "Ads", "type": "list",
                     "items": [{"type": "work", "title": "Roja"}]}],
}


class ParseTests(unittest.TestCase):
    def test_reads_fields_and_treats_no_response_as_empty(self) -> None:
        fields = apply_link_issue.parse_issue_form(ISSUE_BODY)
        self.assertEqual(fields["entry"], "Gandhi Talks")
        self.assertEqual(fields["language"], "Telugu")
        self.assertEqual(fields["apple music link"], "")
        self.assertEqual(fields["source or notes"], "From the label's channel.")

    def test_clean_url_drops_tracking_and_locale(self) -> None:
        clean = apply_link_issue.clean_url
        self.assertEqual(
            clean("https://open.spotify.com/intl-en/album/4EwNouPLy2CIcrDovEsoBx?si=abc"),
            "https://open.spotify.com/album/4EwNouPLy2CIcrDovEsoBx",
        )
        self.assertEqual(
            clean("see https://www.youtube.com/watch?v=FtpOCFGn2QU&si=xyz."),
            "https://www.youtube.com/watch?v=FtpOCFGn2QU",
        )
        self.assertEqual(
            clean("https://music.apple.com/in/album/roja/123?i=456&uo=4"),
            "https://music.apple.com/in/album/roja/123",
        )
        self.assertEqual(clean("no link here"), "")

    def test_clean_url_drops_the_auto_mix_but_keeps_a_real_playlist(self) -> None:
        clean = apply_link_issue.clean_url
        self.assertEqual(
            clean("https://www.youtube.com/watch?v=9-0l8PFBePQ&list=RD9-0l8PFBePQ&start_radio=1"),
            "https://www.youtube.com/watch?v=9-0l8PFBePQ",
        )
        self.assertEqual(clean("https://youtu.be/FtpOCFGn2QU?list=RDFtpOCFGn2QU"), "https://youtu.be/FtpOCFGn2QU")
        self.assertEqual(
            clean("https://www.youtube.com/watch?v=abc&list=PLxyz"),
            "https://www.youtube.com/watch?v=abc&list=PLxyz",
        )
        self.assertEqual(
            clean("https://music.youtube.com/playlist?list=OLAK5uy_n_NfLX"),
            "https://music.youtube.com/playlist?list=OLAK5uy_n_NfLX",
        )


class ApplyTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source_dir = Path(tmp.name)
        (self.source_dir / "01-films.json").write_text(json.dumps(FILMS), encoding="utf-8")
        (self.source_dir / "03-ads.json").write_text(json.dumps(ADS), encoding="utf-8")
        patcher = mock.patch.object(build, "SOURCE_DIR", self.source_dir)
        patcher.start()
        self.addCleanup(patcher.stop)

    def films(self):
        return json.loads((self.source_dir / "01-films.json").read_text(encoding="utf-8"))

    def apply(self, **overrides):
        fields = apply_link_issue.parse_issue_form(ISSUE_BODY)
        fields.update(overrides)
        return apply_link_issue.apply_suggestion(fields, source_dir=self.source_dir)

    def test_writes_links_onto_the_named_language_version(self) -> None:
        applied, notes = self.apply()
        self.assertEqual(applied, [
            ("spotify", "https://open.spotify.com/album/4EwNouPLy2CIcrDovEsoBx", False),
            ("youtube", "https://www.youtube.com/watch?v=FtpOCFGn2QU", False),
        ])
        tamil, telugu = self.films()["subsections"][0]["items"][0]["versions"]
        self.assertEqual(tamil["links"], {"spotify": "https://open.spotify.com/album/tamil111"})
        self.assertEqual(telugu["links"], {provider: url for provider, url, _ in applied})
        self.assertIn("Gandhi Talks (Telugu)", notes[0])

    def test_replacing_a_link_is_applied_but_never_verified(self) -> None:
        fields = apply_link_issue.parse_issue_form(ISSUE_BODY)
        fields.update({"language": "Tamil", "youtube link": ""})
        applied, notes = apply_link_issue.apply_suggestion(
            fields, source_dir=self.source_dir,
            title_of=lambda provider, url: "Gandhi Talks (Original Motion Picture Soundtrack) [Tamil]",
        )
        self.assertEqual(applied, [("spotify", "https://open.spotify.com/album/4EwNouPLy2CIcrDovEsoBx", False)])
        self.assertTrue(any("**replaces** `https://open.spotify.com/album/tamil111`" in note for note in notes))
        self.assertEqual(
            self.films()["subsections"][0]["items"][0]["versions"][0]["links"]["spotify"],
            "https://open.spotify.com/album/4EwNouPLy2CIcrDovEsoBx",
        )

    def test_release_date_can_be_set_alone_and_always_needs_review(self) -> None:
        applied, notes = self.apply(**{"spotify link": "", "youtube link": "", "release date": "2026-01-30"})
        self.assertEqual(applied, [("date", "30-01-2026", False)])
        self.assertEqual(self.films()["subsections"][0]["items"][0]["versions"][1]["date"], "30-01-2026")
        self.assertTrue(any("set to 30-01-2026" in note for note in notes))

        applied, notes = self.apply(**{"spotify link": "", "youtube link": "", "release date": "26-01-2026"})
        self.assertEqual(applied, [("date", "26-01-2026", False)])
        self.assertTrue(any("**changes** 30-01-2026 to 26-01-2026" in note for note in notes))

    def test_several_fixes_in_one_suggestion(self) -> None:
        applied, _ = self.apply(**{
            "release date": "26-01-2026",
            "apple music link": "https://music.apple.com/us/album/gandhi-talks-telugu/1873292215?uo=4",
        })
        self.assertEqual([field for field, _, _ in applied], ["spotify", "appleMusic", "youtube", "date"])

    def test_source_link_is_added_to_the_entry_and_always_reviewed(self) -> None:
        notes_field = "See https://example.com/review. Also https://example.com/review and nothing else"
        applied, notes = self.apply(**{"spotify link": "", "youtube link": "", "source or notes": notes_field})
        self.assertEqual(applied, [("source", "https://example.com/review", False)])
        telugu = self.films()["subsections"][0]["items"][0]["versions"][1]
        self.assertEqual(telugu["sources"], ["https://example.com/review"])

        applied, notes = self.apply(**{"spotify link": "", "youtube link": "", "source or notes": notes_field})
        self.assertEqual(applied, [])
        self.assertTrue(any("already cited" in note for note in notes))

    def test_bad_date_is_reported_not_applied(self) -> None:
        applied, notes = self.apply(**{"spotify link": "", "youtube link": "", "release date": "31-02-2026"})
        self.assertEqual(applied, [])
        self.assertTrue(any("not a date" in note for note in notes))
        self.assertEqual(apply_link_issue.parse_release_date("5/6/2026"), "05-06-2026")
        self.assertEqual(apply_link_issue.parse_release_date("sometime in June"), "")

    def test_rejects_a_song_link_for_a_film(self) -> None:
        applied, notes = self.apply(**{
            "spotify link": "https://open.spotify.com/track/1b9oeKb6CJVQFvsisPci4G", "youtube link": "",
        })
        self.assertEqual(applied, [])
        self.assertTrue(any("album link, not a song" in note for note in notes))

    PLAYLIST = "https://open.spotify.com/playlist/2uSDHkWZoP59mtmcgrwoXk"

    def test_a_visitor_playlist_for_a_film_is_refused(self) -> None:
        applied, notes = self.apply(**{"spotify link": self.PLAYLIST, "youtube link": ""})
        self.assertEqual(applied, [])
        self.assertTrue(any("maintainer can override" in note for note in notes))
        self.assertNotIn("linkOverrides", self.films()["subsections"][0]["items"][0]["versions"][1])

    def test_a_maintainer_can_override_the_film_album_rule(self) -> None:
        fields = apply_link_issue.parse_issue_form(ISSUE_BODY)
        fields.update({"spotify link": self.PLAYLIST, "youtube link": ""})
        applied, notes = apply_link_issue.apply_suggestion(fields, source_dir=self.source_dir, trusted=True)
        self.assertEqual(applied, [("spotify", self.PLAYLIST, False)])
        self.assertTrue(any("maintainer's override" in note for note in notes))
        telugu = self.films()["subsections"][0]["items"][0]["versions"][1]
        self.assertEqual(telugu["links"], {"spotify": self.PLAYLIST})
        self.assertEqual(telugu["linkOverrides"], ["spotify"])
        # A later album link that follows the rule clears the override.
        fields["spotify link"] = "https://open.spotify.com/album/4EwNouPLy2CIcrDovEsoBx"
        apply_link_issue.apply_suggestion(fields, source_dir=self.source_dir)
        telugu = self.films()["subsections"][0]["items"][0]["versions"][1]
        self.assertNotIn("linkOverrides", telugu)

    def test_every_link_a_maintainer_chooses_is_recorded(self) -> None:
        album = "https://open.spotify.com/album/4EwNouPLy2CIcrDovEsoBx"
        fields = apply_link_issue.parse_issue_form(ISSUE_BODY)
        fields.update({"spotify link": album, "youtube link": ""})
        apply_link_issue.apply_suggestion(fields, source_dir=self.source_dir, trusted=True)
        telugu = self.films()["subsections"][0]["items"][0]["versions"][1]
        self.assertEqual((telugu["links"]["spotify"], telugu["linkOverrides"]), (album, ["spotify"]))

    def test_an_override_still_needs_the_right_site(self) -> None:
        fields = apply_link_issue.parse_issue_form(ISSUE_BODY)
        fields.update({"spotify link": "https://evil.example/playlist/x", "youtube link": ""})
        applied, _ = apply_link_issue.apply_suggestion(fields, source_dir=self.source_dir, trusted=True)
        self.assertEqual(applied, [])

    def test_accepts_a_youtube_music_video_for_a_film(self) -> None:
        url = "https://music.youtube.com/watch?v=zyZ3Lmvkl_A"
        applied, notes = self.apply(**{
            "spotify link": "", "youtube link": "", "youtube music link": url + "&si=abc&drli=1",
        })
        self.assertEqual([(key, value) for key, value, _ in applied], [("youtubeMusic", url)])
        self.assertFalse(any("not a direct" in note for note in notes))

    def test_rejects_a_link_on_the_wrong_site(self) -> None:
        applied, notes = self.apply(**{"spotify link": "https://evil.example/album/x", "youtube link": ""})
        self.assertEqual(applied, [])
        self.assertTrue(any("not a direct Spotify link" in note for note in notes))

    def test_ambiguous_title_is_not_touched_until_narrowed(self) -> None:
        # "Roja" is both a film and an ad.
        applied, notes = self.apply(entry="Roja", language="", section="")
        self.assertEqual(applied, [])
        self.assertTrue(any("matches 2 entries" in note for note in notes))

        # A section that names only the category is enough to tell them apart.
        self.assertEqual(len(apply_link_issue.find_targets("Roja", section="Film Compositions")), 1)

        applied, _ = self.apply(entry="Roja", language="", section="Advertisements & Ringtones / Ads",
                                **{"spotify link": ""})
        self.assertEqual(applied, [("youtube", "https://www.youtube.com/watch?v=FtpOCFGn2QU", False)])

    def test_provider_the_section_does_not_use_is_skipped(self) -> None:
        applied, notes = self.apply(entry="Roja", language="", section="Advertisements & Ringtones / Ads",
                                    **{"youtube link": ""})
        self.assertEqual(applied, [])
        self.assertTrue(any("does not show Spotify links" in note for note in notes))

    def test_unknown_entry_and_empty_form_report_why(self) -> None:
        applied, notes = self.apply(entry="No Such Film")
        self.assertEqual(applied, [])
        self.assertTrue(any("No entry titled" in note for note in notes))
        applied, notes = apply_link_issue.apply_suggestion({"entry": "Roja"}, source_dir=self.source_dir)
        self.assertEqual((applied, notes), ([], ["No links, release date or source were given."]))

    def test_different_youtube_videos_are_different_links(self) -> None:
        same = apply_link_issue.same_link
        self.assertFalse(same("https://www.youtube.com/watch?v=euXeFo687sg", "https://www.youtube.com/watch?v=lprQ2BHUy4I"))
        self.assertTrue(same("https://www.youtube.com/watch?v=euXeFo687sg&si=abc", "https://www.youtube.com/watch?v=euXeFo687sg"))
        self.assertFalse(same("https://www.youtube.com/playlist?list=PLa", "https://www.youtube.com/playlist?list=PLb"))
        self.assertTrue(same("https://open.spotify.com/album/x?si=1", "https://open.spotify.com/album/x"))
        self.assertFalse(same("", "https://www.youtube.com/watch?v=lprQ2BHUy4I"))

    def test_a_suggestion_the_site_already_has_counts_as_done(self) -> None:
        done = apply_link_issue.already_in_place
        self.assertTrue(done([], ["Entry: **Roja**", "- YouTube: already linked to this address."]))
        self.assertTrue(done([], ["Entry: **Roja**", "- Release date: already 1992-08-15.", "- Source: `x` is already cited."]))
        self.assertFalse(done([], ["Entry: **Roja**", "- YouTube: already linked to this address.",
                                   "- Spotify: `x` is not a direct Spotify link this entry accepts."]))
        self.assertFalse(done([], ["No entry titled **X** was found."]))
        self.assertFalse(done([("youtube", "u", True)], ["- YouTube: already linked to this address."]))

    def test_summary_quotes_notes_without_applying_them(self) -> None:
        fields = apply_link_issue.parse_issue_form(ISSUE_BODY)
        applied, notes = apply_link_issue.apply_suggestion(fields, source_dir=self.source_dir)
        summary = apply_link_issue.render_summary(applied, notes, fields)
        self.assertIn("Applied 2 changes", summary)
        self.assertIn("> From the label's channel.", summary)


class VerificationTests(unittest.TestCase):
    TELUGU = {"label": "Gandhi Talks", "language": "Telugu", "categoryId": "films"}

    def test_title_must_contain_the_entry_and_not_name_another_language(self) -> None:
        confirms = apply_link_issue.title_confirms
        self.assertTrue(confirms(self.TELUGU, "Gandhi Talks (Original Motion Picture Soundtrack) [Telugu]"))
        self.assertTrue(confirms(self.TELUGU, "Gandhi Talks (Original Motion Picture Soundtrack)"))
        self.assertFalse(confirms(self.TELUGU, "Gandhi Talks (Original Motion Picture Soundtrack) [Tamil]"))
        self.assertFalse(confirms(self.TELUGU, "Some Other Album"))
        self.assertFalse(confirms(self.TELUGU, ""))
        # A score offered for the soundtrack row is not confirmed, and vice versa.
        tamil = {"label": "Padaiyappa", "language": "Tamil", "categoryId": "films"}
        score_row = {"label": "Padaiyappa (Background Score)", "language": "Tamil", "categoryId": "films"}
        self.assertFalse(confirms(tamil, "Padaiyappa (Original Background Score)"))
        self.assertTrue(confirms(score_row, "Padaiyappa (Original Background Score)"))
        self.assertFalse(confirms(score_row, "Padaiyappa (Original Motion Picture Soundtrack)"))
        sequel = {"label": "Ramayana: Part 1", "language": "Hindi", "categoryId": "films"}
        self.assertTrue(confirms(sequel, "Namit Malhotra’s Ramayana [HINDI]"))

    def test_provider_title_uses_public_lookups(self) -> None:
        requested = []

        def fetch(url):
            requested.append(url)
            if "itunes.apple.com" in url:
                return {"results": [{"collectionName": "Roja (Original Motion Picture Soundtrack)"}]}
            return {"title": "Gandhi Talks"}

        title = apply_link_issue.provider_title
        self.assertEqual(title("spotify", "https://open.spotify.com/album/abc", fetch), "Gandhi Talks")
        self.assertEqual(
            title("appleMusic", "https://music.apple.com/in/album/roja/1842069592", fetch),
            "Roja (Original Motion Picture Soundtrack)",
        )
        self.assertIn("id=1842069592", requested[-1])
        self.assertIn("country=IN", requested[-1])
        self.assertEqual(title("youtubeMusic", "https://music.youtube.com/playlist?list=OLAK5uy_x", fetch), "Gandhi Talks")
        self.assertIn("www.youtube.com%2Fplaylist", requested[-1])
        # Nothing public to ask about a YouTube Music album page.
        self.assertEqual(title("youtubeMusic", "https://music.youtube.com/browse/MPREb_x", fetch), "")

    def test_lookup_failure_means_unverified_not_an_error(self) -> None:
        def broken(url):
            raise OSError("network down")

        self.assertEqual(apply_link_issue.provider_title("spotify", "https://open.spotify.com/album/abc", broken), "")

    def test_applied_links_carry_their_verification(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source_dir = Path(tmp)
            (source_dir / "01-films.json").write_text(json.dumps(FILMS), encoding="utf-8")
            titles = {"spotify": "Gandhi Talks [Telugu]", "youtube": "Unrelated video"}
            with mock.patch.object(build, "SOURCE_DIR", source_dir):
                applied, notes = apply_link_issue.apply_suggestion(
                    apply_link_issue.parse_issue_form(ISSUE_BODY), source_dir=source_dir,
                    title_of=lambda provider, url: titles[provider],
                )
        self.assertEqual([(provider, verified) for provider, _, verified in applied],
                         [("spotify", True), ("youtube", False)])
        self.assertTrue(any("confirmed" in note for note in notes))
        self.assertTrue(any("needs review" in note for note in notes))


if __name__ == "__main__":
    unittest.main()
