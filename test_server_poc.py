import unittest

from server_poc import extract_track_uri


TRACK_ID = "4iV5W9uYEdYUVa79Axb7Rh"


class ExtractTrackUriTests(unittest.TestCase):
    def test_extracts_track_from_standard_url_with_query(self):
        self.assertEqual(
            extract_track_uri("https://open.spotify.com/track/{}?si=abc".format(TRACK_ID)),
            "spotify:track:" + TRACK_ID,
        )

    def test_extracts_track_from_localized_url(self):
        self.assertEqual(
            extract_track_uri("https://open.spotify.com/intl-pt/track/{}".format(TRACK_ID)),
            "spotify:track:" + TRACK_ID,
        )

    def test_accepts_track_uri(self):
        self.assertEqual(
            extract_track_uri("spotify:track:" + TRACK_ID),
            "spotify:track:" + TRACK_ID,
        )

    def test_rejects_non_spotify_host(self):
        with self.assertRaises(ValueError):
            extract_track_uri("https://example.com/track/" + TRACK_ID)

    def test_rejects_non_track_spotify_link(self):
        with self.assertRaises(ValueError):
            extract_track_uri("https://open.spotify.com/album/" + TRACK_ID)

    def test_rejects_non_string_input(self):
        with self.assertRaises(ValueError):
            extract_track_uri(None)


if __name__ == "__main__":
    unittest.main()
