#!/usr/bin/env python3
"""Tests for reading lyricists out of Wikipedia film articles."""

from __future__ import annotations

import unittest

import wikipedia_lyricists as lyricists

SOUNDTRACK = '''
The lyrics for the Tamil version were written by [[Vairamuthu]], except "Humma Humma" written by [[Vaali (poet)|Vaali]].

==Track listing==
{{track listing
| headline      = Tamil
| extra_column  = Singer(s)
| all_music     = [[A. R. Rahman]]
| title1        = Humma Humma
| lyrics1       = [[Vaali (poet)|Vaali]]
| extra1        = [[A. R. Rahman]], [[Suresh Peters]]
| title2        = Kannalane
| lyrics2       = [[Vairamuthu]]
}}

{{track listing
| headline      = Hindi (including Urdu)
| all_lyrics    = [[Mehboob Kotwal|Mehboob]]
| all_music     = A. R. Rahman
| title1        = Kehna Hi Kya
}}

==Accolades==
The lyrics were written by [[Some Actor]] according to nobody.
'''


class LyricistExtractionTests(unittest.TestCase):
    def test_track_listings_give_lyricists_per_language_and_song(self) -> None:
        listings = lyricists.parse_track_listings(SOUNDTRACK)
        self.assertEqual([listing["language"] for listing in listings], ["Tamil", "Hindi"])
        self.assertEqual(listings[0]["songs"], [
            {"title": "Humma Humma", "lyricists": ["Vaali"]},
            {"title": "Kannalane", "lyricists": ["Vairamuthu"]},
        ])
        self.assertEqual(listings[1]["lyricists"], ["Mehboob Kotwal"])

    def test_sentences_are_read_outside_award_sections(self) -> None:
        self.assertEqual(lyricists.parse_prose(SOUNDTRACK), [{"language": "Tamil", "lyricists": ["Vairamuthu"]}])

    def test_names_drop_the_composer_and_non_people(self) -> None:
        self.assertEqual(
            lyricists.names_from("[[A. R. Rahman]], [[Gulzar (lyricist)|Gulzar]] and [[Sufi music]]"),
            ["Gulzar"],
        )
        self.assertEqual(lyricists.names_from("Vaali, Vairamuthu & Pa. Vijay, except track 3"), ["Vaali", "Vairamuthu", "Pa. Vijay"])

    def test_untrusted_names_are_dropped_and_spellings_merged(self) -> None:
        settled = lyricists.settle_names({
            "Film_A": {"languages": {"Tamil": ["Anantha Sriram"]}, "songs": [], "loose": {"": ["Aamir Khan"]}},
            "Film_B": {"languages": {"Telugu": ["Ananta Sreeram", "Anantha Sriram"]}, "songs": [], "loose": {"": ["Anantha Sriram"]}},
        })
        self.assertEqual(settled["Film_A"]["languages"], {"Tamil": ["Anantha Sriram"]})
        self.assertEqual(settled["Film_B"]["languages"], {"Telugu": ["Anantha Sriram"], "": ["Anantha Sriram"]})


if __name__ == "__main__":
    unittest.main()
