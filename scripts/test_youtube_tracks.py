#!/usr/bin/env python3
"""Unit tests for finding songs' YouTube videos and lining them up with the
album's songs. No network: the API is replaced by canned answers."""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import build
import youtube_tracks


def films(versions):
    return [{"id": "films", "title": "Films", "subsections": [{"id": "films-main", "title": "Films", "items": [
        {"type": "film", "year": 1992, "versions": versions},
    ]}]}]


class FakeApi:
    """Answers playlistItems and search from tables, counting the cost."""

    def __init__(self, playlists, searches=None):
        self.playlists = playlists
        self.searches = searches or {}
        self.calls = []

    def __call__(self, endpoint, params, key, budget, cost):
        budget.spend(cost)
        self.calls.append((endpoint, params.get("playlistId") or params.get("q")))
        if endpoint == "playlistItems":
            items = self.playlists.get(params["playlistId"])
            if items is None:
                return None
            return {"items": [{"snippet": {"title": title, "resourceId": {"videoId": vid}}} for vid, title in items]}
        if endpoint == "search":
            return {"items": [{"id": {"playlistId": pid}, "snippet": {"title": title}}
                              for pid, title in self.searches.get(params["q"], [])]}
        raise AssertionError(endpoint)


ROJA = [("vid00000001", "Chinna Chinna Aasai"), ("vid00000002", "Kadhal Rojave (From \"Roja\")"), ("Deleted", "Deleted video")]


class FetchTests(unittest.TestCase):
    def setUp(self) -> None:
        # Which album page each playlist belongs to, as YouTube Music tells it.
        self.albums = {"OLAK5uy_roja": {"MPREb_roja"}, "OLAK5uy_fake": {"MPREb_fake"}}
        patcher = mock.patch.object(youtube_tracks.discover_albums.YouTubeMusicClient, "playlist_album_ids",
                                    lambda _client, pid: self.albums[pid])
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_another_artists_album_of_the_same_name_is_not_taken(self) -> None:
        url = "https://music.youtube.com/browse/MPREb_roja"
        target = {"title": "Roja", "language": "Tamil", "tracks": ["Chinna Chinna Aasai", "Kadhal Rojave"]}
        fakes = [("OLAK5uy_fake", "Album - Roja")]
        for found, expected in ((fakes, None), (fakes + [("OLAK5uy_roja", "Album - Roja")], "OLAK5uy_roja")):
            fake = FakeApi({"OLAK5uy_fake": ROJA, "OLAK5uy_roja": ROJA}, {"Roja A. R. Rahman Tamil": found})
            cache = {"byUrl": {}}
            with mock.patch.object(youtube_tracks, "api_get", fake):
                youtube_tracks.update(cache, [(url, {"label": "Roja"}, target)], "key", youtube_tracks.Budget(1000), pause=0)
            self.assertEqual(cache["byUrl"][url].get("playlistId"), expected)

    def test_playlist_links_are_read_and_deleted_videos_left_out(self) -> None:
        url = "https://music.youtube.com/playlist?list=OLAK5uy_roja"
        cache = {"byUrl": {}}
        fake = FakeApi({"OLAK5uy_roja": ROJA})
        with mock.patch.object(youtube_tracks, "api_get", fake):
            found, missing, stopped = youtube_tracks.update(
                cache, [(url, {"label": "Roja"}, {"title": "Roja"})], "key", youtube_tracks.Budget(100), pause=0)
        self.assertEqual((found, missing, stopped), (1, 0, False))
        record = cache["byUrl"][url]
        self.assertEqual(record["videoIds"], ["vid00000001", "vid00000002"])
        self.assertEqual(record["source"], "playlist")

    def test_album_pages_are_searched_and_checked_against_the_songs(self) -> None:
        url = "https://music.youtube.com/browse/MPREb_roja"
        target = {"title": "Roja", "language": "Tamil", "tracks": ["Chinna Chinna Aasai", "Kadhal Rojave"]}
        fake = FakeApi(
            {"PLwrong": [("x" * 11, "Some Other Song")], "OLAK5uy_roja": ROJA},
            {"Roja A. R. Rahman Tamil": [("PLwrong", "Roja hits"), ("OLAK5uy_roja", "Album - Roja")]},
        )
        cache = {"byUrl": {}}
        with mock.patch.object(youtube_tracks, "api_get", fake):
            youtube_tracks.update(cache, [(url, {"label": "Roja"}, target)], "key", youtube_tracks.Budget(1000), pause=0)
        self.assertEqual(cache["byUrl"][url]["playlistId"], "OLAK5uy_roja")
        self.assertEqual(cache["byUrl"][url]["source"], "search")

    def test_a_search_that_finds_nothing_is_remembered_and_retried_later(self) -> None:
        url = "https://music.youtube.com/browse/MPREb_none"
        cache = {"byUrl": {}}
        with mock.patch.object(youtube_tracks, "api_get", FakeApi({})):
            youtube_tracks.update(cache, [(url, {"label": "Nothing"}, {"title": "Nothing", "tracks": ["A"]})],
                                  "key", youtube_tracks.Budget(1000), pause=0)
        self.assertTrue(cache["byUrl"][url]["missing"])
        self.assertFalse(youtube_tracks.due(cache["byUrl"][url]))
        self.assertTrue(youtube_tracks.due({"missing": True, "checked": "2000-01-01"}))

    def test_the_budget_stops_the_run_and_keeps_what_was_found(self) -> None:
        targets = [
            ("https://music.youtube.com/playlist?list=OLAK5uy_roja", {"label": "Roja"}, {"title": "Roja"}),
            ("https://music.youtube.com/browse/MPREb_more", {"label": "More"}, {"title": "More", "tracks": ["A"]}),
        ]
        cache = {"byUrl": {}}
        with mock.patch.object(youtube_tracks, "api_get", FakeApi({"OLAK5uy_roja": ROJA})):
            found, _missing, stopped = youtube_tracks.update(cache, targets, "key", youtube_tracks.Budget(50), pause=0)
        self.assertEqual(found, 1)
        self.assertTrue(stopped)
        self.assertNotIn("https://music.youtube.com/browse/MPREb_more", cache["byUrl"])

    def test_without_a_key_nothing_is_fetched(self) -> None:
        with mock.patch.dict(os.environ, {"YOUTUBE_API_KEY": ""}), \
                mock.patch.object(youtube_tracks, "api_get", side_effect=AssertionError("no requests")), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(youtube_tracks.main([]), 0)
        self.assertIn("YOUTUBE_API_KEY is not set", out.getvalue())


    def test_only_official_album_playlists_are_taken_from_a_search(self) -> None:
        url = "https://music.youtube.com/browse/MPREb_roja"
        target = {"title": "Roja", "language": "Tamil", "tracks": ["Chinna Chinna Aasai", "Kadhal Rojave"]}
        fake = FakeApi({"PLfan": ROJA}, {"Roja A. R. Rahman Tamil": [("PLfan", "Roja songs")]})
        cache = {"byUrl": {}}
        with mock.patch.object(youtube_tracks, "api_get", fake):
            youtube_tracks.update(cache, [(url, {"label": "Roja"}, target)], "key", youtube_tracks.Budget(1000), pause=0)
        self.assertTrue(cache["byUrl"][url]["missing"])


class BuildTests(unittest.TestCase):
    def apply(self, versions, by_url):
        categories = films(versions)
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "youtube-tracks.json"
            path.write_text(json.dumps({"byUrl": by_url}), encoding="utf-8")
            build.apply_youtube_tracks(categories, path)
        return categories[0]["subsections"][0]["items"][0]["versions"]

    def test_songs_are_matched_by_title_whatever_the_order(self) -> None:
        url = "https://music.youtube.com/browse/MPREb_roja"
        [version] = self.apply(
            [{"language": "Tamil", "title": "Roja", "links": {"youtubeMusic": url},
              "tracks": ["Kadhal Rojave", "Chinna Chinna Aasai", "Thamizha Thamizha"]}],
            {url: {"tracks": ["Chinna Chinna Aasai", "Kadhal Rojave (From \"Roja\")"], "videoIds": ["v1", "v2"]}},
        )
        self.assertEqual(version["trackIdsBy"]["youtube"], ["v2", "v1", ""])

    def test_songs_sharing_a_title_get_their_own_videos(self) -> None:
        url = "https://music.youtube.com/playlist?list=OLAK5uy_indira"
        [version] = self.apply(
            [{"title": "Indira", "links": {"youtubeMusic": url},
              "tracks": ["Tholi Tholi", "Laali Laali", "Earuvaka", "Laali Laali"]}],
            {url: {"tracks": ["Tholi Tholi", "Laali Laali", "Earuvaka", "Laali Laali"], "videoIds": ["v1", "v2", "v3", "v4"]}},
        )
        self.assertEqual(version["trackIdsBy"]["youtube"], ["v1", "v2", "v3", "v4"])

    def test_a_few_spelling_differences_fall_back_to_position(self) -> None:
        url = "https://music.youtube.com/playlist?list=OLAK5uy_x"
        [version] = self.apply(
            [{"title": "Roja", "links": {"youtubeMusic": url}, "tracks": ["Chinna Chinna Aasai", "Kaadhal Rojaave", "Rukkumani"]}],
            {url: {"tracks": ["Chinna Chinna Aasai", "Kadhal Rojave", "Rukkumani"], "videoIds": ["v1", "v2", "v3"]}},
        )
        self.assertEqual(version["trackIdsBy"]["youtube"], ["v1", "v2", "v3"])

    def test_position_is_not_used_when_youtube_has_another_order(self) -> None:
        url = "https://music.youtube.com/playlist?list=OLAK5uy_kd"
        [version] = self.apply(
            [{"title": "Kaadhal Desam", "links": {"youtubeMusic": url},
              "tracks": ["Ennai Kaanavillaiye", "Hello Doctor", "Mustafa Mustafa", "O Vennila"]}],
            {url: {"tracks": ["Mustafaa Mustafaa", "Anbay", "O Vennilla", "Hello Doctor"], "videoIds": ["v1", "v2", "v3", "v4"]}},
        )
        self.assertEqual(version["trackIdsBy"]["youtube"], ["", "v4", "v1", "v3"])

    def test_an_album_without_songs_takes_youtubes_and_keeps_other_ids(self) -> None:
        url = "https://www.youtube.com/playlist?list=PLx"
        [version] = self.apply(
            [{"title": "Jukebox", "links": {"youtube": url}, "trackIdsBy": {"appleMusic": []}}],
            {url: {"tracks": ["One", "Two"], "videoIds": ["v1", "v2"]}},
        )
        self.assertEqual(version["tracks"], ["One", "Two"])
        self.assertEqual(version["trackIdsBy"], {"appleMusic": [], "youtube": ["v1", "v2"]})

    def test_albums_not_found_are_left_alone(self) -> None:
        url = "https://music.youtube.com/browse/MPREb_none"
        [version] = self.apply([{"title": "X", "links": {"youtubeMusic": url}, "tracks": ["A"]}],
                               {url: {"missing": True}})
        self.assertNotIn("trackIdsBy", version)


if __name__ == "__main__":
    unittest.main()
