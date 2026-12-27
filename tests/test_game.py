import unittest

from quale_a_musica.game import DEFAULT_SONGS_PER_PLAYER, GameLobby


class GameLobbyTests(unittest.TestCase):
    def test_starts_with_default_song_count_and_no_players(self):
        lobby = GameLobby()

        self.assertEqual(lobby.songs_per_player, DEFAULT_SONGS_PER_PLAYER)
        self.assertEqual(lobby.snapshot(set())["players"], [])

    def test_add_player_normalizes_name_and_creates_empty_submission_count(self):
        lobby = GameLobby()

        player = lobby.add_player("  Rafa  ")

        self.assertEqual(player.name, "Rafa")
        self.assertEqual(player.songs_submitted, 0)
        self.assertTrue(player.id)

    def test_rejects_empty_or_duplicate_player_names(self):
        lobby = GameLobby()
        lobby.add_player("Rafa")

        for name in (" ", "rafa"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                lobby.add_player(name)

    def test_rejects_player_names_longer_than_32_characters(self):
        with self.assertRaises(ValueError):
            GameLobby().add_player("x" * 33)

    def test_updates_song_count_only_to_positive_integers(self):
        lobby = GameLobby()

        lobby.set_songs_per_player(7)
        self.assertEqual(lobby.songs_per_player, 7)
        for invalid_amount in (0, -1, True, 1.5):
            with self.subTest(amount=invalid_amount), self.assertRaises(ValueError):
                lobby.set_songs_per_player(invalid_amount)

    def test_snapshot_marks_connected_players(self):
        lobby = GameLobby()
        player = lobby.add_player("Rafa")

        snapshot = lobby.snapshot({player.id})

        self.assertTrue(snapshot["players"][0]["connected"])
        self.assertFalse(lobby.snapshot(set())["players"][0]["connected"])


if __name__ == "__main__":
    unittest.main()
