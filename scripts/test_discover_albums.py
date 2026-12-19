#!/usr/bin/env python3
"""Unit tests for weekly release discovery and Apple Music link resolution."""

from __future__ import annotations

import contextlib
import io
import unittest
from unittest import mock

import discover_albums


HIS_CHANNEL = "UCtJe0RYzgPddQXKtWduxz_w"


def spotify_album(**overrides):
    album = {
        "id": "abc123",
        "name": "Tere Ishk Mein (Original Motion Picture Soundtrack)",
        "album_type": "album",
        "release_date": "2025-11-21",
        "release_date_precision": "day",
        "external_urls": {"spotify": "https://open.spotify.com/album/abc123"},
        "external_ids": {"upc": "190000000000"},
        "tracks": {"items": [{"name": "Title Track"}]},
    }
    album.update(overrides)
    return album


class CleanAppleUrlTests(unittest.TestCase):
    def test_strips_tracking_params(self) -> None:
        self.assertEqual(
            discover_albums.clean_apple_url(
                "https://music.apple.com/in/album/tere-ishk-mein/1734620250?uo=4"
            ),
            "https://music.apple.com/in/album/tere-ishk-mein/1734620250",
        )

    def test_rejects_non_apple_hosts(self) -> None:
        self.assertEqual(discover_albums.clean_apple_url("https://example.com/album/x"), "")
        self.assertEqual(discover_albums.clean_apple_url(""), "")
        self.assertEqual(discover_albums.clean_apple_url(None), "")


class ItunesCollectionTests(unittest.TestCase):
    def test_filters_to_collections_with_links(self) -> None:
        payload = {
            "results": [
                {"wrapperType": "artist", "artistName": "A.R. Rahman"},
                {
                    "wrapperType": "collection",
                    "collectionName": "Roja",
                    "collectionViewUrl": "https://music.apple.com/in/album/roja/1",
                },
                {"wrapperType": "collection", "collectionName": "No URL"},
            ]
        }
        collections = discover_albums.itunes_collections(payload)
        self.assertEqual(len(collections), 1)
        self.assertEqual(collections[0]["collectionName"], "Roja")


class AppleTermSearchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.subject = {
            "categoryId": "films",
            "type": "filmVersion",
            "label": "Ponniyin Selvan Part - 1",
            "language": "Tamil",
            "year": 2022,
            "versionYear": 2022,
        }

    def test_picks_matching_soundtrack(self) -> None:
        results = [
            {
                "collectionName": "Ponniyin Selvan Part - 1 (Original Motion Picture Soundtrack)",
                "artistId": 3249567,
                "artistName": "A.R. Rahman",
                "releaseDate": "2022-09-05T07:00:00Z",
                "collectionViewUrl": "https://music.apple.com/in/album/ps1/1734620250?uo=4",
            },
            {
                "collectionName": "Unrelated Hits",
                "artistName": "Someone Else",
                "releaseDate": "2010-01-01T07:00:00Z",
                "collectionViewUrl": "https://music.apple.com/in/album/other/2",
            },
        ]
        self.assertEqual(
            discover_albums.pick_apple_term_search_link(self.subject, results),
            "https://music.apple.com/in/album/ps1/1734620250",
        )

    def test_requires_rahman_in_result(self) -> None:
        results = [
            {
                "collectionName": "Ponniyin Selvan Part - 1",
                "artistName": "Cover Band",
                "releaseDate": "2022-09-05T07:00:00Z",
                "collectionViewUrl": "https://music.apple.com/in/album/cover/3",
            }
        ]
        self.assertEqual(discover_albums.pick_apple_term_search_link(self.subject, results), "")

    def test_a_profile_sharing_his_name_is_not_him(self) -> None:
        def result(artist_id, artist, number):
            return {"collectionName": "Ponniyin Selvan Part - 1", "artistId": artist_id, "artistName": artist,
                    "releaseDate": "2022-09-05T07:00:00Z",
                    "collectionViewUrl": f"https://music.apple.com/in/album/ps1/{number}"}
        url = "https://music.apple.com/in/album/ps1/{}".format
        fake = result(1892019945, "A. R. Rahman", 1)
        shared = result(454295032, "Hans Zimmer & A.R. Rahman", 2)
        fake_shared = result(454295032, "Hans Zimmer & A. R. Rahman", 3)
        pages = {url(1): {"1892019945"}, url(2): {"454295032", "3249567"}, url(3): {"454295032", "1892019945"}}

        def pick(*results, **kwargs):
            with contextlib.redirect_stderr(io.StringIO()):
                return discover_albums.pick_apple_term_search_link(self.subject, list(results), **kwargs)

        self.assertEqual(pick(fake, page_artist_ids=pages.get), "")
        self.assertEqual(pick(fake, result(3249567, "A.R. Rahman", 4), page_artist_ids=pages.get), url(4))
        # Named second, he is looked for among the page's credited artists.
        self.assertEqual(pick(fake, fake_shared, shared, page_artist_ids=pages.get), url(2))
        self.assertEqual(pick(fake_shared, page_artist_ids=pages.get), "")
        self.assertEqual(pick(shared), "")
        self.assertEqual(pick(shared, page_artist_ids=lambda _url: set()), "")

    def test_rejects_wrong_language_release(self) -> None:
        results = [
            {
                "collectionName": "Ponniyin Selvan Part - 1 (Telugu) [Original Motion Picture Soundtrack]",
                "artistId": 3249567,
                "artistName": "A.R. Rahman",
                "releaseDate": "2022-09-05T07:00:00Z",
                "collectionViewUrl": "https://music.apple.com/in/album/ps1-telugu/4",
            }
        ]
        self.assertEqual(discover_albums.pick_apple_term_search_link(self.subject, results), "")

    def test_below_minimum_score_is_rejected(self) -> None:
        results = [
            {
                "collectionName": "Ponniyin Selvan Part - 1",
                "artistId": 3249567,
                "artistName": "A.R. Rahman",
                "collectionViewUrl": "https://music.apple.com/in/album/ps1/5",
            }
        ]
        self.assertEqual(
            discover_albums.pick_apple_term_search_link(self.subject, results, minimum_score=10_000),
            "",
        )


class ReleaseEntryTests(unittest.TestCase):
    def test_builds_entry_with_links_and_date(self) -> None:
        entry = discover_albums.build_release_entry(
            spotify_album(),
            apple_url="https://music.apple.com/in/album/tere-ishk-mein/999",
        )
        self.assertEqual(entry["type"], "work")
        self.assertEqual(entry["year"], 2025)
        self.assertEqual(entry["date"], "21-11-2025")
        self.assertEqual(entry["links"]["spotify"], "https://open.spotify.com/album/abc123")
        self.assertEqual(entry["links"]["appleMusic"], "https://music.apple.com/in/album/tere-ishk-mein/999")
        self.assertEqual(entry["sources"], ["https://open.spotify.com/album/abc123"])

    def test_year_precision_omits_date(self) -> None:
        entry = discover_albums.build_release_entry(
            spotify_album(release_date="2025", release_date_precision="year")
        )
        self.assertEqual(entry["year"], 2025)
        self.assertNotIn("date", entry)

    def test_note_includes_detected_language_and_single(self) -> None:
        album = spotify_album(
            name="Sukoon (From Tere Ishk Mein) [Hindi]",
            album_type="single",
        )
        note = discover_albums.release_note(album)
        self.assertIn("Hindi", note)
        self.assertIn("Single", note)
        self.assertIn("Auto-added", note)


class DedupeTests(unittest.TestCase):
    def test_matches_existing_spotify_url(self) -> None:
        album = spotify_album()
        self.assertTrue(
            discover_albums.is_existing_release(
                album, {"https://open.spotify.com/album/abc123"}, []
            )
        )

    def test_matches_curated_short_title_same_year(self) -> None:
        album = spotify_album()
        labels = [("Tere Ishk Mein", 2025)]
        self.assertTrue(discover_albums.is_existing_release(album, set(), labels))

    def test_same_title_distant_year_is_new(self) -> None:
        album = spotify_album()
        labels = [("Tere Ishk Mein", 2010)]
        self.assertFalse(discover_albums.is_existing_release(album, set(), labels))

    def test_unrelated_album_is_new(self) -> None:
        album = spotify_album(name="Completely Different Album")
        labels = [("Tere Ishk Mein", 2025)]
        self.assertFalse(discover_albums.is_existing_release(album, set(), labels))


class ClassifyAlbumTests(unittest.TestCase):
    def _album_with_tracks(self, track_artists, name="Some Album"):
        return spotify_album(
            name=name,
            tracks={"items": [
                {"name": f"Track {i}", "artists": [{"name": artist}]}
                for i, artist in enumerate(track_artists)
            ]},
        )

    def test_accepts_album_where_rahman_dominates(self) -> None:
        album = self._album_with_tracks(["A.R. Rahman"] * 8)
        ok, reason = discover_albums.classify_album(album)
        self.assertTrue(ok, reason)

    def test_rejects_multi_composer_compilation(self) -> None:
        album = self._album_with_tracks(["A.R. Rahman"] * 4 + ["Mani Sharma"] * 8)
        ok, reason = discover_albums.classify_album(album)
        self.assertFalse(ok)
        self.assertIn("4/12", reason)

    def test_rejects_album_without_track_data(self) -> None:
        ok, _ = discover_albums.classify_album(spotify_album(tracks={"items": []}))
        self.assertFalse(ok)


class AlternateVersionRoutingTests(unittest.TestCase):
    def test_remix_and_lofi_route_to_versions_subsection(self) -> None:
        for name in (
            "Yenge Enathu Kavithai - Afro DnB",
            "Anbae Idhu Nejam – Lofi",
            "Nenjukkule (Instrumental)",
            "Kadhal Sadugudu - Unplugged",
            "Nisa Risa (Re Imagined)",
        ):
            self.assertEqual(
                discover_albums.target_subsection_id(name),
                discover_albums.VERSIONS_SUBSECTION_ID,
                name,
            )

    def test_regular_soundtrack_routes_to_main_subsection(self) -> None:
        self.assertEqual(
            discover_albums.target_subsection_id("Main Vaapas Aaunga (Original Motion Picture Soundtrack)"),
            discover_albums.MAIN_SUBSECTION_ID,
        )

    def test_default_category_has_both_subsections(self) -> None:
        category = discover_albums.load_new_releases_category(
            discover_albums.NEW_RELEASES_PATH.parent / "does-not-exist.json"
        )
        ids = [subsection["id"] for subsection in category["subsections"]]
        self.assertEqual(
            ids,
            [discover_albums.MAIN_SUBSECTION_ID, discover_albums.VERSIONS_SUBSECTION_ID],
        )


class SubsumptionTests(unittest.TestCase):
    def _single(self, track_names, name="Sukoon (From \"Tere Ishk Mein\") - Single", album_id="single1"):
        return spotify_album(
            id=album_id,
            name=name,
            album_type="single",
            tracks={"items": [{"name": n, "artists": [{"name": "A.R. Rahman"}]} for n in track_names]},
        )

    def _full_album(self, track_names, album_id="album1"):
        return spotify_album(
            id=album_id,
            name="Tere Ishk Mein (Original Motion Picture Soundtrack)",
            album_type="album",
            tracks={"items": [{"name": n, "artists": [{"name": "A.R. Rahman"}]} for n in track_names]},
        )

    def test_single_contained_in_album_is_subsumed(self) -> None:
        single = self._single(['Sukoon (From "Tere Ishk Mein")'])
        album = self._full_album(["Sukoon", "Title Track"])
        self.assertTrue(discover_albums.single_subsumed_by_album(single, album))

    def test_different_version_single_is_kept(self) -> None:
        single = self._single(["Sukoon - Lofi"], name="Sukoon (Lofi)")
        album = self._full_album(["Sukoon", "Title Track"])
        self.assertFalse(discover_albums.single_subsumed_by_album(single, album))

    def test_album_never_subsumed_by_album(self) -> None:
        album_a = self._full_album(["Sukoon"], album_id="a")
        album_b = self._full_album(["Sukoon", "More"], album_id="b")
        self.assertFalse(discover_albums.single_subsumed_by_album(album_a, album_b))

    def test_from_hint_slugs_extracted(self) -> None:
        single = self._single(['Sukoon (From "Tere Ishk Mein")'])
        self.assertIn("tere-ishk-mein", discover_albums.from_hint_slugs(single))


class StubSpotify:
    def __init__(self, albums_by_id):
        self.albums_by_id = albums_by_id

    def full_albums(self, ids):
        return [self.albums_by_id[i] for i in ids if i in self.albums_by_id]


def curated_target(label, current_spotify=""):
    subject = {
        "categoryId": "films",
        "category": "Film Compositions",
        "subsectionId": "hindi-undubbed",
        "subsection": "Hindi films",
        "entryIndex": 1,
        "type": "work",
        "label": label,
        "language": "",
        "year": None,
        "date": "",
        "versionYear": None,
        "providers": ["spotify", "youtubeMusic", "appleMusic", "youtube"],
    }
    target = {"links": {"spotify": current_spotify} if current_spotify else {}}
    return subject, target


class PromotionTests(unittest.TestCase):
    def _full_album(self):
        return spotify_album(
            id="album1",
            name="Main Vaapas Aaunga (Original Motion Picture Soundtrack)",
            artists=[{"name": "A.R. Rahman"}],
            total_tracks=8,
            external_urls={"spotify": "https://open.spotify.com/album/album1"},
            tracks={"items": [
                {"name": n, "artists": [{"name": "A.R. Rahman"}]}
                for n in ["Vo Nahin", "Kya Kamaal Hai", "Title Track"]
            ]},
        )

    def _single(self, track_names):
        return spotify_album(
            id="single1",
            name='Vo Nahin (From "Main Vaapas Aaunga")',
            album_type="single",
            tracks={"items": [{"name": n, "artists": [{"name": "A.R. Rahman"}]} for n in track_names]},
        )

    def _promote(self, current_spotify, stub_albums):
        album = self._full_album()
        targets = [curated_target("Main Vaapas Aaunga", current_spotify)]
        return discover_albums.promote_album_to_curated(
            StubSpotify(stub_albums), album,
            {"spotify": "https://open.spotify.com/album/album1"},
            targets, dry_run=True,
        )

    def test_promotes_when_curated_entry_has_no_link(self) -> None:
        promoted, subject, reason = self._promote("", {})
        self.assertTrue(promoted, reason)
        self.assertEqual(subject["label"], "Main Vaapas Aaunga")

    def test_replaces_pre_release_single_link(self) -> None:
        single = self._single(['Vo Nahin (From "Main Vaapas Aaunga")'])
        promoted, _, reason = self._promote(
            "https://open.spotify.com/album/single1", {"single1": single}
        )
        self.assertTrue(promoted, reason)

    def test_keeps_single_with_unreleased_song(self) -> None:
        single = self._single(["Unreleased Bonus Song"])
        promoted, _, reason = self._promote(
            "https://open.spotify.com/album/single1", {"single1": single}
        )
        self.assertFalse(promoted)
        self.assertIn("songs not on the album", reason)

    def test_never_replaces_existing_album_link(self) -> None:
        other_album = spotify_album(id="other", album_type="album")
        promoted, _, reason = self._promote(
            "https://open.spotify.com/album/other", {"other": other_album}
        )
        self.assertFalse(promoted)
        self.assertIn("already links a full album", reason)

    def test_a_link_a_maintainer_chose_is_never_replaced(self) -> None:
        links = {"spotify": "https://open.spotify.com/album/album1", "appleMusic": "https://music.apple.com/in/album/x/1"}
        single = self._single(['Vo Nahin (From "Main Vaapas Aaunga")'])
        subject, target = curated_target("Main Vaapas Aaunga", "https://open.spotify.com/album/single1")
        target["linkOverrides"] = ["spotify"]
        promoted, _, reason = discover_albums.promote_album_to_curated(
            StubSpotify({"single1": single}), self._full_album(), links, [(subject, target)], dry_run=True)
        self.assertFalse(promoted)
        self.assertIn("chosen by a maintainer", reason)
        # A vouched-for Apple Music link stays when the Spotify album arrives.
        subject, target = curated_target("Main Vaapas Aaunga")
        subject = {**subject, "providers": ["spotify", "appleMusic"]}
        target["linkOverrides"] = ["appleMusic"]
        with mock.patch.object(discover_albums, "write_provider_link_replacing") as write, \
                mock.patch.object(discover_albums, "write_release_date_to_source"):
            promoted, _, _ = discover_albums.promote_album_to_curated(
                StubSpotify({}), self._full_album(), links, [(subject, target)])
        self.assertTrue(promoted)
        self.assertEqual([call.args[2] for call in write.call_args_list], ["spotify"])

    def test_reaudit_keeps_an_entry_a_maintainer_vouched_for(self) -> None:
        def other(album_id):
            return spotify_album(id=album_id, name=album_id, tracks={"items": [
                {"name": "Song", "artists": [{"id": "6jMPDgDop4FIHMm642o27B", "name": "Ar Rahman"}]}]})

        def entry(album_id, **extra):
            return {"type": "work", "title": album_id, "links": {"spotify": f"https://open.spotify.com/album/{album_id}"}, **extra}
        category = {"id": "new-releases", "subsections": [
            {"id": "auto-discovered", "items": [entry("chosen", linkOverrides=["spotify"]), entry("found")]}]}
        saved = []
        with mock.patch.object(discover_albums, "load_new_releases_category", return_value=category), \
                mock.patch.object(discover_albums, "save_new_releases_category", saved.append), \
                mock.patch.object(discover_albums, "load_source_categories", return_value=[]), \
                contextlib.redirect_stderr(io.StringIO()):
            removed = discover_albums.reaudit_new_releases(StubSpotify({"chosen": other("chosen"), "found": other("found")}))
        self.assertEqual(removed, 1)
        self.assertEqual([item["title"] for sub in saved[0]["subsections"] for item in sub["items"]], ["chosen"])

    def test_an_override_moves_with_its_entry(self) -> None:
        row = {"title": "Genie", "links": {"spotify": "https://open.spotify.com/album/g"}, "linkOverrides": ["spotify"]}
        film = discover_albums.released_film_item(row, spotify_album(), "Tamil")
        self.assertEqual(film["versions"][0]["linkOverrides"], ["spotify"])
        other = {"versions": []}
        self.assertTrue(discover_albums.add_single_to_film(other, row, "Tamil"))
        self.assertEqual(other["singles"][0]["linkOverrides"], ["spotify"])

    def test_unrelated_album_does_not_match(self) -> None:
        album = self._full_album()
        targets = [curated_target("Completely Different Film")]
        promoted, subject, _ = discover_albums.promote_album_to_curated(
            StubSpotify({}), album,
            {"spotify": "https://open.spotify.com/album/album1"},
            targets, dry_run=True,
        )
        self.assertFalse(promoted)
        self.assertIsNone(subject)

    def test_alternate_versions_and_singles_never_promote(self) -> None:
        remix = spotify_album(name="Main Vaapas Aaunga (Lofi Remix)", artists=[{"name": "A.R. Rahman"}])
        single = spotify_album(album_type="single", artists=[{"name": "A.R. Rahman"}])
        targets = [curated_target("Main Vaapas Aaunga")]
        for album in (remix, single):
            promoted, _, _ = discover_albums.promote_album_to_curated(
                StubSpotify({}), album, {"spotify": "https://open.spotify.com/album/x"}, targets, dry_run=True,
            )
            self.assertFalse(promoted)


class YouTubeMusicTests(unittest.TestCase):
    def _payload(self, his_channel=HIS_CHANNEL):
        channels = {"A.R. Rahman": his_channel, "Someone Else": "UCother"}

        def item(browse_id, title, subtitle_runs):
            return {"musicResponsiveListItemRenderer": {
                "navigationEndpoint": {"browseEndpoint": {"browseId": browse_id}},
                "flexColumns": [
                    {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": title}]}}},
                    {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [
                        {"text": t, "navigationEndpoint": {"browseEndpoint": {"browseId": channels[t]}}} if t in channels else {"text": t}
                        for t in subtitle_runs]}}},
                ],
            }}
        return {"contents": {"sectionListRenderer": {"contents": [
            {"musicShelfRenderer": {"contents": [
                item("MPREb_roja", "Roja (Tamil)", ["EP", " • ", "A.R. Rahman", " • ", "1992"]),
                item("VLPLnotanalbum", "Some Playlist", ["Playlist"]),
                item("MPREb_other", "Unrelated Hits", ["Album", " • ", "Someone Else", " • ", "2010"]),
            ]}},
        ]}}}

    def test_extracts_only_album_browse_ids(self) -> None:
        albums = discover_albums.ytmusic_albums_from_payload(self._payload())
        self.assertEqual([a["browseId"] for a in albums], ["MPREb_roja", "MPREb_other"])
        self.assertEqual(albums[0]["url"], "https://music.youtube.com/browse/MPREb_roja")
        self.assertIn("1992", albums[0]["subtitle"])

    def test_picks_matching_album(self) -> None:
        subject = {
            "categoryId": "films",
            "type": "filmVersion",
            "label": "Roja",
            "language": "Tamil",
            "year": 1992,
            "versionYear": 1992,
        }
        albums = discover_albums.ytmusic_albums_from_payload(self._payload())
        self.assertEqual(
            discover_albums.pick_ytmusic_link(subject, albums),
            "https://music.youtube.com/browse/MPREb_roja",
        )

    def test_a_channel_sharing_his_name_is_not_him(self) -> None:
        subject = {"categoryId": "films", "type": "filmVersion", "label": "Roja", "language": "Tamil",
                   "year": 1992, "versionYear": 1992}
        albums = discover_albums.ytmusic_albums_from_payload(self._payload("UCQX_TMHDcecSFW3HReIs7-A"))
        self.assertIn("A.R. Rahman", albums[0]["subtitle"])
        self.assertEqual(discover_albums.pick_ytmusic_link(subject, albums), "")

    def test_rejects_wrong_language_and_non_rahman(self) -> None:
        subject = {
            "categoryId": "films",
            "type": "filmVersion",
            "label": "Roja",
            "language": "Hindi",
            "year": 1992,
            "versionYear": 1992,
        }
        albums = discover_albums.ytmusic_albums_from_payload(self._payload())
        # Tamil-tagged album must not satisfy the Hindi version.
        self.assertEqual(discover_albums.pick_ytmusic_link(subject, albums), "")

    def test_an_album_with_a_playlist_is_linked_by_its_playlist(self) -> None:
        payload = {"contents": [{"musicResponsiveListItemRenderer": {
            "navigationEndpoint": {"browseEndpoint": {"browseId": "MPREb_roja"}},
            "overlay": {"musicItemThumbnailOverlayRenderer": {"content": {"musicPlayButtonRenderer": {
                "playNavigationEndpoint": {"watchPlaylistEndpoint": {"playlistId": "OLAK5uy_roja"}}}}}},
            "flexColumns": [{"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": "Roja"}]}}}],
        }}]}
        [album] = discover_albums.ytmusic_albums_from_payload(payload)
        self.assertEqual(album["playlistId"], "OLAK5uy_roja")
        self.assertEqual(album["url"], "https://music.youtube.com/playlist?list=OLAK5uy_roja")
        self.assertEqual(album["browseUrl"], "https://music.youtube.com/browse/MPREb_roja")

    def test_album_pages_are_upgraded_only_to_the_same_albums_playlist(self) -> None:
        class FakeYouTubeMusic:
            def search_albums(self, query):
                return [
                    {"browseId": "MPREb_other", "playlistId": "OLAK5uy_other", "url": "https://music.youtube.com/playlist?list=OLAK5uy_other"},
                    {"browseId": "MPREb_roja", "playlistId": "OLAK5uy_roja", "url": "https://music.youtube.com/playlist?list=OLAK5uy_roja"},
                ]
        categories = [{"id": "films", "title": "Films", "subsections": [{"id": "films-main", "title": "Films", "items": [
            {"type": "film", "year": 1992, "versions": [
                {"language": "Tamil", "title": "Roja", "links": {"youtubeMusic": "https://music.youtube.com/browse/MPREb_roja"}},
                {"language": "Hindi", "title": "Roja", "links": {"youtubeMusic": "https://music.youtube.com/browse/MPREb_gone"}},
            ]},
        ]}]}]
        written = []
        with mock.patch.object(discover_albums, "load_source_categories", return_value=categories), \
                mock.patch.object(discover_albums.build, "load_link_cache", return_value={}), \
                mock.patch.object(discover_albums, "write_provider_link_replacing",
                                  side_effect=lambda _dir, subject, provider, url: written.append((subject["language"], url)) or True), \
                contextlib.redirect_stderr(io.StringIO()):
            upgraded = discover_albums.upgrade_ytmusic_album_links(FakeYouTubeMusic())
        self.assertEqual(upgraded, 1)
        self.assertEqual(written, [("Tamil", "https://music.youtube.com/playlist?list=OLAK5uy_roja")])

    def test_query_includes_language(self) -> None:
        subject = {"label": "Roja", "language": "Tamil"}
        self.assertEqual(discover_albums.ytmusic_query(subject), "Roja Tamil A.R. Rahman")


class ArtworkTests(unittest.TestCase):
    def test_apple_lookup_params(self) -> None:
        self.assertEqual(
            discover_albums.apple_lookup_params(
                "https://music.apple.com/in/album/roja-original-motion-picture-soundtrack/1842069592"
            ),
            ("1842069592", "IN"),
        )
        self.assertEqual(discover_albums.apple_lookup_params("https://example.com/x"), ("", ""))

    def test_spotify_album_image_prefers_300px(self) -> None:
        album = {"images": [
            {"url": "https://i.scdn.co/image/big", "width": 640},
            {"url": "https://i.scdn.co/image/medium", "width": 300},
            {"url": "https://i.scdn.co/image/small", "width": 64},
        ]}
        self.assertEqual(discover_albums.spotify_album_image(album), "https://i.scdn.co/image/medium")
        self.assertEqual(discover_albums.spotify_album_image({"images": []}), "")


class SpotifyHelpersTests(unittest.TestCase):
    def test_album_id_from_url(self) -> None:
        self.assertEqual(
            discover_albums.spotify_album_id_from_url("https://open.spotify.com/album/1yhVL?si=x"),
            "1yhVL",
        )
        self.assertEqual(discover_albums.spotify_album_id_from_url("https://example.com"), "")
        self.assertEqual(discover_albums.spotify_album_id_from_url(None), "")

    def test_release_date_parts(self) -> None:
        year, day = discover_albums.spotify_release_date_parts(spotify_album())
        self.assertEqual((year, day), (2025, "21-11-2025"))
        year, day = discover_albums.spotify_release_date_parts(
            spotify_album(release_date="2025-11", release_date_precision="month")
        )
        self.assertEqual((year, day), (2025, ""))


class NewReleasesCategoryTests(unittest.TestCase):
    def test_default_category_passes_site_validation_shape(self) -> None:
        category = discover_albums.load_new_releases_category(
            discover_albums.NEW_RELEASES_PATH.parent / "does-not-exist.json"
        )
        self.assertEqual(category["id"], "new-releases")
        self.assertEqual(category["subsections"][0]["type"], "list")
        required_category_keys = {"id", "num", "title", "subsections"}
        required_subsection_keys = {"id", "num", "title", "type", "items"}
        self.assertTrue(required_category_keys <= category.keys())
        self.assertTrue(required_subsection_keys <= category["subsections"][0].keys())

    def test_entries_sorted_newest_first(self) -> None:
        category = discover_albums.load_new_releases_category(
            discover_albums.NEW_RELEASES_PATH.parent / "does-not-exist.json"
        )
        category["subsections"][0]["items"] = [
            {"type": "work", "title": "Old", "year": 2024, "date": "01-01-2024", "links": {}},
            {"type": "work", "title": "New", "year": 2026, "date": "15-05-2026", "links": {}},
        ]
        import json
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "06-new-releases.json"
            discover_albums.save_new_releases_category(category, path)
            saved = json.loads(path.read_text(encoding="utf-8"))
        titles = [item["title"] for item in saved["subsections"][0]["items"]]
        self.assertEqual(titles, ["New", "Old"])


class GraduateForthcomingTests(unittest.TestCase):
    TODAY = __import__("datetime").date(2026, 11, 28)

    def album(self, **overrides):
        album = spotify_album(
            id="full1",
            name="Inji Vellam (Original Motion Picture Soundtrack)",
            release_date="2026-11-20",
            tracks={"items": [
                {"name": "Song One", "artists": [{"name": "A.R. Rahman"}]},
                {"name": "Song Two", "artists": [{"name": "A.R. Rahman"}]},
            ]},
        )
        album.update(overrides)
        return album

    def test_full_album_qualifies(self) -> None:
        self.assertTrue(discover_albums.album_is_soundtrack_of(self.album(), "Inji Vellam", today=self.TODAY))

    def test_single_remix_other_title_old_and_compilation_do_not(self) -> None:
        check = lambda album, title="Inji Vellam": discover_albums.album_is_soundtrack_of(
            album, title, today=self.TODAY)
        self.assertFalse(check(self.album(album_type="single")))
        self.assertFalse(check(self.album(name="Inji Vellam (Lofi Remix)")))
        self.assertFalse(check(self.album(), "Dilkashi"))
        self.assertFalse(check(self.album(release_date="1991-07-29")))
        self.assertFalse(check(self.album(tracks={"items": [
            {"name": "A", "artists": [{"name": "Someone Else"}]},
            {"name": "B", "artists": [{"name": "Another"}]},
        ]})))

    def test_language_prefers_wikipedia_then_spotify(self) -> None:
        sections = [{"kind": "film-upcoming", "entries": [{"title": "Inji Vellam", "language": "Tamil"}]}]
        self.assertEqual(discover_albums.film_language_for("Inji Vellam", self.album(), sections), "Tamil")
        telugu = self.album(name="Inji Vellam (Telugu) (Original Motion Picture Soundtrack)")
        self.assertEqual(discover_albums.film_language_for("Inji Vellam", telugu), "Telugu")
        self.assertEqual(discover_albums.film_language_for("Inji Vellam", self.album()), "Other")

    def test_moves_only_entries_whose_link_is_a_full_album(self) -> None:
        import json
        import tempfile
        from pathlib import Path

        class FakeSpotify:
            def full_albums(_, ids):
                albums = {"full1": self.album(), "single1": self.album(id="single1", album_type="single")}
                return [albums[album_id] for album_id in ids]

        category = {
            "id": "films", "num": "01", "title": "Film Compositions",
            "subsections": [
                {"id": "films-main", "num": "1", "title": "Films", "type": "films", "items": []},
                {"id": "forthcoming", "num": "8", "title": "Forthcoming", "type": "list", "items": [
                    {"type": "work", "title": "Inji Vellam", "note": "Dir. Mani Ratnam",
                     "links": {"spotify": "https://open.spotify.com/album/full1"},
                     "aliases": ["Adugu Adugulo"], "singles": [{"title": "Aachi Aachi"}],
                     "sources": ["https://en.wikipedia.org/wiki/Inji_Vellam"]},
                    {"type": "work", "title": "Inji Vellam 2",
                     "links": {"spotify": "https://open.spotify.com/album/single1"}},
                    {"type": "work", "title": "No Link Yet"},
                ]},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "01-films.json"
            path.write_text(json.dumps(category), encoding="utf-8")
            moved = discover_albums.graduate_forthcoming_albums(
                FakeSpotify(), today=self.TODAY, source_dir=Path(tmp))
            saved = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(moved, 1)
        main, forthcoming = (subsection["items"] for subsection in saved["subsections"])
        self.assertEqual([item["title"] for item in forthcoming], ["Inji Vellam 2", "No Link Yet"])
        self.assertEqual(main[0]["year"], 2026)
        self.assertEqual(main[0]["note"], "Dir. Mani Ratnam · Soundtrack released")
        self.assertEqual(main[0]["versions"][0]["title"], "Inji Vellam")
        self.assertEqual(main[0]["singles"], [{"title": "Aachi Aachi"}])
        self.assertEqual(main[0]["aliases"], ["Adugu Adugulo"])
        self.assertEqual(main[0]["versions"][0]["date"], "20-11-2026")
        self.assertEqual(main[0]["versions"][0]["links"], {"spotify": "https://open.spotify.com/album/full1"})

    def test_pending_film_labels_do_not_mark_an_album_as_already_curated(self) -> None:
        categories = [{
            "id": "films", "title": "Films",
            "subsections": [
                {"id": "forthcoming", "title": "Forthcoming", "items": [{"type": "work", "title": "Inji Vellam"}]},
                {"id": "films-main", "title": "Films", "items": [{"type": "work", "title": "Peddi", "year": 2026}]},
            ],
        }]
        _, labels = discover_albums.existing_release_index(categories)
        self.assertEqual([label for label, _ in labels], ["Peddi"])


class SequelTitleMatchTests(unittest.TestCase):
    def subject(self, language):
        return {"label": "Ramayana: Part 1", "language": language, "year": 2026, "versionYear": 2026,
                "categoryId": "films", "type": "filmVersion"}

    def test_album_without_the_sequel_marker_is_accepted(self) -> None:
        telugu = {"title": "“Namit Malhotra’s Ramayana” (Telugu)", "subtitle": "EP • A.R. Rahman • 2026", "artistIds": [HIS_CHANNEL],
                  "url": "https://music.youtube.com/browse/MPREb_te"}
        tamil = {"title": "“Namit Malhotra’s Ramayana” (Tamil)", "subtitle": "EP • A.R. Rahman • 2026", "artistIds": [HIS_CHANNEL],
                 "url": "https://music.youtube.com/browse/MPREb_ta"}
        self.assertEqual(discover_albums.pick_ytmusic_link(self.subject("Telugu"), [tamil, telugu]), telugu["url"])
        apple = {"wrapperType": "collection", "artistId": 3249567, "artistName": "A.R. Rahman & Rakendu Mouli",
                 "collectionName": "Ramayana (Original Motion Picture Soundtrack) - Telugu",
                 "releaseDate": "2026-10-21T07:00:00Z",
                 "collectionViewUrl": "https://music.apple.com/in/album/ramayana-telugu/1?uo=4"}
        self.assertEqual(
            discover_albums.pick_apple_term_search_link(self.subject("Telugu"), [apple]),
            "https://music.apple.com/in/album/ramayana-telugu/1",
        )

    def test_sequel_marker_is_only_dropped_at_the_end(self) -> None:
        self.assertTrue(discover_albums.build.label_in_name("Ramayana: Part 1", "Namit Malhotra's Ramayana [HINDI]"))
        self.assertFalse(discover_albums.build.label_in_name("Part 1", "Some Album Part 2"))
        self.assertFalse(discover_albums.build.label_in_name("Gandhi Talks", "Gandhi"))


class CreditsTests(unittest.TestCase):
    def test_splits_combined_artist_credit_and_drops_the_composer(self) -> None:
        self.assertEqual(
            discover_albums.split_artist_names("A.R. Rahman, Shreya Ghoshal & Arijit Singh feat. Kumar Vishwas"),
            ["Shreya Ghoshal", "Arijit Singh", "Kumar Vishwas"],
        )
        # A different Rahman is a performer, not the composer.
        self.assertEqual(discover_albums.split_artist_names("A.R. Rahman & A.R. Ameen"), ["A.R. Ameen"])

    def test_track_names_lose_the_from_film_decoration(self) -> None:
        self.assertEqual(discover_albums.clean_track_name('Sukoon (From "Tere Ishk Mein")'), "Sukoon")
        self.assertEqual(discover_albums.clean_track_name("Jai Jai Ram (Orchestral)"), "Jai Jai Ram (Orchestral)")

    def test_artists_are_ordered_by_number_of_tracks(self) -> None:
        credits = discover_albums.build_credits([
            ("Song One", "A.R. Rahman, Guest Singer", 11),
            ("Song Two", "A.R. Rahman, Lead Singer", ""),
            ("Song Three", "Lead Singer & A.R. Rahman", "t3"),
            ("Song One", "A.R. Rahman, Guest Singer", 14),
        ])
        self.assertEqual(credits["artists"], ["Lead Singer", "Guest Singer"])
        self.assertEqual(credits["tracks"], ["Song One", "Song Two", "Song Three"])
        self.assertEqual(credits["trackIds"], ["11", "", "t3"])
        # A song's own credits keep the composer where the provider names him.
        self.assertEqual(credits["trackArtists"], [
            ["A. R. Rahman", "Guest Singer"], ["A. R. Rahman", "Lead Singer"], ["Lead Singer", "A. R. Rahman"],
        ])

    def test_another_recording_under_the_same_title_is_kept(self) -> None:
        # Indira (Telugu) has two "Laali Laali"s: Harini's and Hariharan's.
        credits = discover_albums.build_credits([
            ("Laali Laali", "Harini, A.R. Rahman, Vairamuthu", "id4"),
            ("Earuvaka", "T. L. Maharajan, A.R. Rahman", "id5"),
            ("Laali Laali", "Hariharan, A.R. Rahman, Vairamuthu", "id6"),
            ("Laali Laali", "Hariharan, A.R. Rahman, Vairamuthu", "id6"),
        ])
        self.assertEqual(credits["tracks"], ["Laali Laali", "Earuvaka", "Laali Laali"])
        self.assertEqual(credits["trackIds"], ["id4", "id5", "id6"])

    def test_credits_from_spotify_and_itunes_payloads(self) -> None:
        album = spotify_album(tracks={"items": [
            {"name": 'Title (From "Film")', "id": "sp1", "artists": [{"name": "A.R. Rahman"}, {"name": "Singer A"}]},
        ]})
        self.assertEqual(
            discover_albums.spotify_album_credits(album),
            {"artists": ["Singer A"], "tracks": ["Title"], "trackIds": ["sp1"],
             "trackArtists": [["A. R. Rahman", "Singer A"]], "schema": discover_albums.CREDITS_ENTRY_SCHEMA},
        )
        payload = {"results": [
            {"wrapperType": "collection", "artistName": "A.R. Rahman"},
            {"wrapperType": "track", "trackName": "Title", "trackId": 1442492183, "artistName": "A.R. Rahman & Singer B"},
        ]}
        self.assertEqual(
            discover_albums.itunes_album_credits(payload),
            {"artists": ["Singer B"], "tracks": ["Title"], "trackIds": ["1442492183"],
             "trackArtists": [["A. R. Rahman", "Singer B"]], "schema": discover_albums.CREDITS_ENTRY_SCHEMA},
        )


class ExtrasRowTests(unittest.TestCase):
    """A film's background score, instrumental album and dialogues album
    each live on a row of their own; matching must not cross them over."""

    def film_row(self, label="Padaiyappa", language="Tamil"):
        return {"label": label, "language": language, "year": 1999, "versionYear": 1999,
                "categoryId": "films", "type": "filmVersion", "providers": ["spotify"]}

    def album(self, name, album_id="x1"):
        return spotify_album(
            id=album_id, name=name, release_date="1999-04-10",
            external_urls={"spotify": f"https://open.spotify.com/album/{album_id}"},
            artists=[{"name": "A.R. Rahman"}], total_tracks=8,
        )

    def attach(self, album_name):
        import json
        import tempfile
        from pathlib import Path
        from unittest import mock

        category = {"id": "films", "num": "01", "title": "Film Compositions", "subsections": [
            {"id": "films-main", "num": "1", "title": "Films", "type": "films", "items": [
                {"type": "film", "year": 1999, "versions": [
                    {"language": "Tamil", "title": "Padaiyappa",
                     "links": {"spotify": "https://open.spotify.com/album/main"}}]},
            ]}]}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(discover_albums, "SOURCE_DIR", Path(tmp)):
            (Path(tmp) / "01-films.json").write_text(json.dumps(category), encoding="utf-8")
            targets = list(discover_albums.iter_link_targets([category]))
            attached, _, reason = discover_albums.attach_companion_to_film(
                self.album(album_name, "x9"), {"spotify": "https://open.spotify.com/album/x9"}, targets)
            saved = json.loads((Path(tmp) / "01-films.json").read_text(encoding="utf-8"))
        self.assertTrue(attached, reason)
        return saved["subsections"][0]["items"][0]["versions"][-1]

    def test_attached_score_has_no_language_but_dialogues_do(self) -> None:
        score = self.attach("Padaiyappa (Original Background Score)")
        self.assertEqual(score["title"], "Padaiyappa (Background Score)")
        self.assertNotIn("language", score)
        dialogues = self.attach("Padaiyappa (Dialogues)")
        self.assertEqual(dialogues["language"], "Tamil")

    def test_row_kind_comes_from_the_title_suffix(self) -> None:
        kind = discover_albums.build.version_kind
        self.assertEqual(kind("Padaiyappa (Background Score)"), "score")
        self.assertEqual(kind("Roja (Instrumental)"), "instrumental")
        self.assertEqual(kind("Peddi (Dialogues)"), "dialogues")
        self.assertEqual(kind("Padaiyappa"), "")
        self.assertEqual(kind("Ramayana (Introduction)"), "")
        self.assertEqual(discover_albums.build.base_title("Padaiyappa (Background Score)"), "Padaiyappa")
        self.assertEqual(discover_albums.build.extra_title("Peddi", "dialogues"), "Peddi (Dialogues)")

    def test_album_kind_comes_from_its_name(self) -> None:
        kind = discover_albums.build.album_kind
        self.assertEqual(kind("Padaiyappa (Original Background Score)"), "score")
        self.assertEqual(kind("Kadhalikka Neramillai Ost"), "score")
        self.assertEqual(kind("Uyire Instrumental (Original Motion Picture Soundtrack)"), "instrumental")
        self.assertEqual(kind("Peddi (Dialogues) [TELUGU]"), "dialogues")
        self.assertEqual(kind("Padayppa (Original Motion Picture Soundtrack)"), "")

    def test_score_album_is_not_matched_to_the_soundtrack_row(self) -> None:
        score = self.album("Padaiyappa (Original Background Score)")
        soundtrack = self.album("Padaiyappa (Original Motion Picture Soundtrack)", "x2")
        row = self.film_row()
        score_row = self.film_row("Padaiyappa (Background Score)")
        self.assertEqual(discover_albums.build.spotify_album_score(row, score), -1)
        self.assertGreaterEqual(discover_albums.build.spotify_album_score(row, soundtrack), 80)
        self.assertGreaterEqual(discover_albums.build.spotify_album_score(score_row, score), 80)
        self.assertEqual(discover_albums.build.spotify_album_score(score_row, soundtrack), -1)

    def test_cover_versions_are_never_matched(self) -> None:
        cover = {"wrapperType": "collection", "artistName": "A.R. Rahman",
                 "collectionName": "Suthi Suthi Vandhiga (From \"Padaiyappa\") [Cover Version] - Single",
                 "releaseDate": "1999-01-01T00:00:00Z",
                 "collectionViewUrl": "https://music.apple.com/in/album/x/1"}
        self.assertEqual(discover_albums.apple_candidate_score(self.film_row(), cover), -1)

    def test_another_rahmans_album_is_never_matched(self) -> None:
        names = discover_albums.build.names_rahman
        self.assertTrue(names("A.R. Rahman"))
        self.assertTrue(names("AR Rahman & Shreya Ghoshal"))
        self.assertTrue(names("A. R. Rahman"))
        self.assertFalse(names("Anisur Rahman Rana"))
        self.assertFalse(names("Ummeed Global Ki Dilkashi Wali Rahmani"))
        other = {"wrapperType": "collection", "artistName": "Anisur Rahman Rana",
                 "collectionName": "Padaiyappa - Single", "releaseDate": "1999-01-01T00:00:00Z",
                 "collectionViewUrl": "https://music.apple.com/in/album/x/2"}
        self.assertEqual(discover_albums.apple_candidate_score(self.film_row(), other), -1)
        album = self.album("Padaiyappa (Original Motion Picture Soundtrack)", "x3")
        album["artists"] = [{"name": "Anisur Rahman Rana"}]
        for track in album.get("tracks", {}).get("items", []):
            track["artists"] = [{"name": "Anisur Rahman Rana"}]
        self.assertEqual(discover_albums.build.spotify_album_score(self.film_row(), album), -1)

    def test_spotify_profile_sharing_his_name_is_not_him(self) -> None:
        real = {"id": "1mYsTxnqsietFxj1OgoGbG", "name": "A.R. Rahman"}
        for name in ("Ar Rahman", "A.R. Rahman"):
            fake = {"id": "6jMPDgDop4FIHMm642o27B", "name": name}
            for artist, his in ((real, True), (fake, False)):
                with self.subTest(name=name, artist=artist["id"]):
                    album = self.album("Padaiyappa (Original Motion Picture Soundtrack)", "x4")
                    album["artists"] = [artist]
                    album["tracks"] = {"items": [{"name": "Minsara Kanna", "artists": [artist]}]}
                    self.assertEqual(discover_albums.build.spotify_album_score(self.film_row(), album) > 0, his)
                    self.assertEqual(discover_albums.classify_album(album)[0], his)
        # A singer's album that credits him on its tracks is still his.
        album["artists"] = [{"id": "singer", "name": "Some Singer"}]
        album["tracks"] = {"items": [{"name": "Minsara Kanna", "artists": [fake, real]}]}
        self.assertGreater(discover_albums.build.spotify_album_score(self.film_row(), album), 0)
        self.assertTrue(discover_albums.classify_album(album)[0])

    def test_extras_album_is_filed_under_its_film(self) -> None:
        score = self.album("Padaiyappa (Original Background Score)")
        targets = [(self.film_row(), {}), (self.film_row("Narasimha", "Telugu"), {})]
        self.assertIsNone(discover_albums.find_curated_match(score, targets))
        subject, _ = discover_albums.find_curated_match(score, targets, film_of_extras=True)
        self.assertEqual(subject["label"], "Padaiyappa")
        self.assertTrue(discover_albums.is_companion_album(score))
        self.assertFalse(discover_albums.is_companion_album(self.album("Padaiyappa (Original Motion Picture Soundtrack)")))


class BackfillOrderTests(unittest.TestCase):
    def targets(self):
        return [
            ({"label": "Roja", "year": 1992}, {}),
            ({"label": "Peddi", "year": 2026, "versionYear": 2026}, {}),
            ({"label": "Bombay", "year": 1995}, {}),
            ({"label": "Thug Life", "year": 2025}, {}),
            ({"label": "Undated"}, {}),
        ]

    def order(self, limit=0):
        from datetime import date
        import random

        ordered = discover_albums.order_backfill_targets(
            self.targets(), limit, today=date(2026, 11, 28), rng=random.Random(7),
        )
        return [subject["label"] for subject, _ in ordered]

    def test_recent_entries_go_first_newest_first(self) -> None:
        ordered = self.order()
        self.assertEqual(ordered[:2], ["Peddi", "Thug Life"])
        self.assertEqual(sorted(ordered[2:]), ["Bombay", "Roja", "Undated"])

    def test_limit_keeps_recent_entries(self) -> None:
        self.assertEqual(self.order(limit=2), ["Peddi", "Thug Life"])


class FilmSinglesTests(unittest.TestCase):
    FILMS = {
        "id": "films", "num": "01", "title": "Film Compositions",
        "subsections": [{"id": "films-main", "num": "1", "title": "Films", "type": "films", "items": [
            {"type": "film", "year": 2026, "versions": [
                {"language": "Tamil", "title": "MoonWalk", "links": {"spotify": "https://open.spotify.com/album/album1"}},
            ]},
            {"type": "film", "year": 2026, "versions": [
                {"language": "Hindi", "title": "Ramayana: Part 1"},
                {"language": "Hindi", "title": "Ramayana: Part 1 (Background Score)"},
            ]},
            {"type": "film", "year": 1995, "versions": [{"language": "Tamil", "title": "Muthu"}]},
        ]}],
    }

    def entry(self, title, note="Single · Auto-added via weekly Spotify discovery", spotify="s1", date="02-12-2026"):
        return {"type": "work", "title": title, "note": note, "year": int(date[-4:]), "date": date,
                "links": {"spotify": f"https://open.spotify.com/album/{spotify}"},
                "sources": [f"https://open.spotify.com/album/{spotify}"]}

    def test_hints_come_from_the_from_tag_or_a_promo_title(self) -> None:
        hints = discover_albums.single_film_hints
        self.assertEqual(hints('Jee Ley (From "Moonwalk")'), {"moonwalk"})
        self.assertEqual(hints("Song", ['Song (From "Moon Walk")']), {"moonwalk"})
        self.assertEqual(hints("Main Vaapas Aaunga Teaser Theme"), {"mainvaapasaaunga"})
        self.assertEqual(hints("Ramayana (The Introduction Theme)"), {"ramayana"})
        self.assertEqual(hints("Rama Theme"), {"rama"})
        self.assertEqual(hints("Kuchi Kuchi Rakkamma"), set())
        self.assertEqual(hints("Muthu (Original Motion Picture Soundtrack)"), set())

    def test_film_found_by_any_album_title_or_the_name_before_a_colon(self) -> None:
        find = discover_albums.find_film_for_hints
        self.assertEqual(find([self.FILMS], {"moonwalk"}, 2026)["versions"][0]["title"], "MoonWalk")
        self.assertEqual(find([self.FILMS], {"ramayana"}, 2026)["versions"][0]["title"], "Ramayana: Part 1")
        self.assertIsNone(find([self.FILMS], {"rama"}, 2026))

    def test_language_from_tag_note_or_apple_genre(self) -> None:
        language = discover_albums.single_language
        self.assertEqual(language('Jai Jai Rama (From "Ramayana") [MALAYALAM]'), "Malayalam")
        self.assertEqual(language("Song", note="Kannada · Single · Auto-added"), "Kannada")
        self.assertEqual(language("Song", note="Single · Auto-added", apple_genre="Bollywood"), "Hindi")
        self.assertEqual(language("Song", note="Tamil/Telugu · Single"), "")
        self.assertEqual(language("Song"), "")

    def test_singles_move_onto_their_film_and_others_stay(self) -> None:
        import copy
        import json
        import tempfile
        from pathlib import Path

        new_releases = {"id": "new-releases", "num": "10", "title": "Latest Releases", "subsections": [
            {"id": "auto-discovered", "num": "1", "title": "Albums & Singles", "type": "list", "items": [
                self.entry('Jee Ley (From "Moonwalk") [TELUGU]', spotify="s1"),
                self.entry("Ramayana Trailer Theme", spotify="s2", date="02-08-2026"),
                self.entry('Again (From "Moonwalk")', spotify="album1"),
                self.entry("Kuchi Kuchi Rakkamma", spotify="s3"),
                self.entry('Album (From "Moonwalk")', note="Auto-added via weekly Spotify discovery", spotify="s4"),
            ]},
        ]}
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "01-films.json").write_text(json.dumps(copy.deepcopy(self.FILMS)), encoding="utf-8")
            (Path(tmp) / "06-new-releases.json").write_text(json.dumps(new_releases), encoding="utf-8")
            moved = discover_albums.link_film_singles(source_dir=Path(tmp))
            films = json.loads((Path(tmp) / "01-films.json").read_text(encoding="utf-8"))
            left = json.loads((Path(tmp) / "06-new-releases.json").read_text(encoding="utf-8"))
        self.assertEqual(moved, 3)
        moonwalk, ramayana, _ = films["subsections"][0]["items"]
        self.assertEqual(moonwalk["singles"], [{
            "title": 'Jee Ley (From "Moonwalk") [TELUGU]', "language": "Telugu", "date": "02-12-2026",
            "links": {"spotify": "https://open.spotify.com/album/s1"},
            "sources": ["https://open.spotify.com/album/s1"],
        }])
        self.assertEqual([single["title"] for single in ramayana["singles"]], ["Ramayana Trailer Theme"])
        self.assertNotIn("language", ramayana["singles"][0])
        self.assertEqual(
            [item["title"] for item in left["subsections"][0]["items"]],
            ["Kuchi Kuchi Rakkamma", 'Album (From "Moonwalk")'],
        )

    def test_hints_see_past_brackets_and_spacing_inside_the_from_tag(self) -> None:
        hints = discover_albums.single_film_hints
        self.assertIn("moonwalk", hints('Yethu (From "Moonwalk (Original Motion Picture Soundtrack)")'))
        self.assertIn("injivellam", hints('Achchi Achchi [From "Inji Vellam (Hindi)"]'))
        self.assertIn("padayappa", hints('Minsara Kanna (From" Padayappa")'))
        self.assertEqual(hints("Song (Fromage)"), set())
        self.assertEqual(discover_albums.single_language('Achchi Achchi [From "Inji Vellam (Hindi)"]'), "Hindi")
        self.assertEqual(discover_albums.single_language('Padhe Padhe (From "Gandhi Talks") (Telugu)'), "Telugu")

    def test_forthcoming_films_are_found_by_title_and_alias(self) -> None:
        pending = {"type": "work", "title": "Inji Vellam", "year": 2027, "aliases": ["Adugu Adugulo"],
                   "links": {"spotify": "https://open.spotify.com/album/s9"}}
        films = {"id": "films", "subsections": [
            {"id": "forthcoming", "items": [pending, {"type": "work", "title": "Muthu"}]},
            {"id": "foreign-ost", "items": [{"type": "work", "title": "Pele", "year": 2016}]},
            *self.FILMS["subsections"],
        ]}
        find = discover_albums.find_film_for_hints
        self.assertIs(find([films], {"injivellam"}, 2026), pending)
        self.assertIs(find([films], {"aduguadugulo"}, 2026), pending)
        self.assertIsNone(find([films], {"pele"}, 2026))
        # A single years before the film is another song of that name.
        self.assertIsNone(find([films], {"injivellam"}, 2024))
        # A dated film of that name wins over an undated forthcoming one.
        self.assertEqual(find([films], {"muthu"}, 2026)["year"], 1995)
        # Its own link is a stand-in, so that single still joins the list.
        single = self.entry('Aachi Aachi (From "Inji Vellam")', spotify="s9")
        self.assertTrue(discover_albums.add_single_to_film(pending, single, "Tamil"))
        self.assertFalse(discover_albums.add_single_to_film(pending, single, "Tamil"))

    def test_search_never_gives_a_single_another_languages_release(self) -> None:
        single = {"type": "filmSingle", "label": 'Yethu (From "Moonwalk")', "language": "Hindi", "year": 2026,
                  "versionYear": 2026, "languageEvidenceRequired": True}
        tamil = {"artistId": 3249567, "artistName": "A.R. Rahman & Vivek", "releaseDate": "2026-02-24T08:00:00Z",
                 "collectionName": 'Yethu (From "Moonwalk (Original Motion Picture Soundtrack)") - Single',
                 "collectionViewUrl": "https://music.apple.com/in/album/yethu/1"}
        pick = discover_albums.pick_apple_term_search_link
        self.assertEqual(pick(single, [tamil]), "")
        self.assertEqual(pick({**single, "language": ""}, [tamil]), "")
        self.assertTrue(pick({**single, "languageEvidenceRequired": False}, [tamil]))
        film = {"title": "Moonwalk (Original Motion Picture Soundtrack)", "subtitle": "EP • A.R. Rahman • 2026", "artistIds": [HIS_CHANNEL], "url": "album"}
        song = {"title": 'Yethu (From "Moonwalk")', "subtitle": "Single • A.R. Rahman • 2026", "artistIds": [HIS_CHANNEL], "url": "song"}
        one_language = {**single, "languageEvidenceRequired": False}
        self.assertEqual(discover_albums.pick_ytmusic_link(one_language, [film]), "")
        self.assertEqual(discover_albums.pick_ytmusic_link(one_language, [film, song]), "song")

    def test_spotify_link_decides_whether_two_singles_are_one(self) -> None:
        def row(spotify, apple):
            return {"links": {key: url for key, url in (("spotify", spotify), ("appleMusic", apple)) if url}}
        same = discover_albums.same_release
        self.assertFalse(same(row("s1", "a1"), row("s2", "a1")))
        self.assertTrue(same(row("s1", "a1"), row("s1?si=x", "")))
        self.assertTrue(same(row("", "a1"), row("s1", "a1")))
        self.assertFalse(same(row("s1", ""), row("", "a1")))

    def test_track_name_drops_a_film_name_with_brackets_in_it(self) -> None:
        clean = discover_albums.clean_track_name
        self.assertEqual(clean('Achchi Achchi [From "Inji Vellam (Hindi)"]'), "Achchi Achchi")
        self.assertEqual(clean('Macarena (From "Moonwalk")'), "Macarena")


class CatalogListingTests(unittest.TestCase):
    """The API lists albums, then singles, and the page the two share comes
    back without its singles, so each group must be listed on its own."""

    def test_groups_are_listed_separately_and_every_page_is_read(self) -> None:
        import urllib.parse

        groups = {"album": [f"a{i}" for i in range(72)], "single": [f"s{i}" for i in range(120)]}

        class FakeCatalog(discover_albums.SpotifyCatalogClient):
            def _get(self, url):
                query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
                offset, limit = int(query.get("offset", 0)), int(query["limit"])
                wanted = query["include_groups"].split(",")
                listing = [(group, album_id) for group in wanted for album_id in groups[group]]
                page = listing[offset:offset + limit]
                items = [{"id": album_id} for group, album_id in page if group == page[0][0]]
                query["offset"] = offset + limit
                more = offset + limit < len(listing)
                return {"items": items, "total": len(listing),
                        "next": f"https://api.example/albums?{urllib.parse.urlencode(query)}" if more else None}

        albums = FakeCatalog(client_id="x", client_secret="y").artist_albums("artist")
        self.assertEqual([album["id"] for album in albums], groups["album"] + groups["single"])


class DiscoverFilmSinglesTests(unittest.TestCase):
    """A single that names its film reaches the film, even when a single in
    another language has the same title or the song is on the film's album."""

    def test_each_language_of_a_song_reaches_its_film(self) -> None:
        import json
        import tempfile
        from datetime import date
        from pathlib import Path
        from unittest import mock

        today = date.today()

        def release(album_id, name, album_type="single", tracks=None):
            return spotify_album(
                id=album_id, name=name, album_type=album_type, release_date=today.isoformat(),
                external_urls={"spotify": f"https://open.spotify.com/album/{album_id}"},
                tracks={"items": [{"name": track, "artists": [{"name": "A.R. Rahman"}]} for track in tracks or [name]]},
            )

        catalog = [
            release("film", "MoonWalk (Original Motion Picture Soundtrack)", "album", ["Tinga", "Yethu"]),
            release("have", 'Tinga (From "Moonwalk") [HINDI]'),
            release("tinga", 'Tinga (From "Moonwalk") [TELUGU]'),
            release("yethu-hi", 'Yethu (From "Moonwalk")'),
            release("yethu-te", 'Yethu (From "Moonwalk")'),
            release("loose", "Asha Forever"),
        ]

        class FakeSpotify:
            def artist_albums(self, artist_id):
                assert artist_id == "1mYsTxnqsietFxj1OgoGbG", artist_id
                return catalog

            def full_albums(self, ids):
                return [album for album in catalog if album["id"] in ids]

        link = "https://open.spotify.com/album/{}".format
        films = {"id": "films", "num": "01", "title": "Films", "subsections": [
            {"id": "films-main", "num": "1", "title": "Films", "type": "films", "items": [
                {"type": "film", "year": today.year,
                 "versions": [{"language": "Tamil", "title": "MoonWalk", "links": {"spotify": link("film")}}],
                 "singles": [{"title": 'Tinga (From "Moonwalk") [HINDI]', "language": "Hindi", "links": {"spotify": link("have")}}]},
            ]},
        ]}
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)
            (source / "01-films.json").write_text(json.dumps(films), encoding="utf-8")
            new_releases = source / "06-new-releases.json"
            with mock.patch.object(discover_albums, "SOURCE_DIR", source), \
                    mock.patch.object(discover_albums.build, "SOURCE_DIR", source), \
                    mock.patch.object(discover_albums, "NEW_RELEASES_PATH", new_releases), \
                    mock.patch.object(discover_albums, "save_state"), \
                    mock.patch.object(discover_albums, "load_new_releases_category",
                                      lambda path=new_releases, load=discover_albums.load_new_releases_category: load(path)), \
                    mock.patch.object(discover_albums, "save_new_releases_category",
                                      lambda category, path=new_releases, save=discover_albums.save_new_releases_category: save(category, path)), \
                    mock.patch.object(discover_albums, "resolve_apple_link", return_value=("", "")):
                added = discover_albums.discover_new_releases(FakeSpotify(), None, {"artistId": "6jMPDgDop4FIHMm642o27B"}, 90)
                discover_albums.link_film_singles(source_dir=source)
            film = json.loads((source / "01-films.json").read_text(encoding="utf-8"))["subsections"][0]["items"][0]
            left = json.loads(new_releases.read_text(encoding="utf-8"))["subsections"][0]["items"]
        self.assertEqual(added, 4)
        self.assertEqual({single["links"]["spotify"] for single in film["singles"]},
                         {link("have"), link("tinga"), link("yethu-hi"), link("yethu-te")})
        self.assertEqual([item["title"] for item in left], ["Asha Forever"])



if __name__ == "__main__":
    unittest.main()
