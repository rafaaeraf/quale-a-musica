import unittest
from unittest.mock import patch

from quale_a_musica.game import DEFAULT_SONGS_PER_PLAYER, GameLobby
from quale_a_musica.spotify import InvalidTrackLink


TRACK_ID = "4iV5W9uYEdYUVa79Axb7Rh"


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

    def test_submits_spotify_track_and_keeps_link_out_of_public_snapshot(self):
        lobby = GameLobby(songs_per_player=1)
        player = lobby.add_player("Rafa")

        submission = lobby.submit_song(
            player.id,
            "https://open.spotify.com/track/{}?si=abc".format(TRACK_ID),
        )

        self.assertEqual(submission.track_uri, "spotify:track:" + TRACK_ID)
        self.assertEqual(player.songs_submitted, 1)
        self.assertNotIn("songs", lobby.snapshot(set())["players"][0])

    def test_accepts_duplicate_tracks_as_independent_submissions(self):
        lobby = GameLobby(songs_per_player=2)
        player = lobby.add_player("Rafa")
        link = "spotify:track:" + TRACK_ID

        first = lobby.submit_song(player.id, link)
        second = lobby.submit_song(player.id, link)

        self.assertNotEqual(first.id, second.id)
        self.assertEqual(first.track_uri, second.track_uri)
        self.assertEqual(player.songs_submitted, 2)

    def test_rejects_invalid_track_link(self):
        lobby = GameLobby()
        player = lobby.add_player("Rafa")

        with self.assertRaises(InvalidTrackLink):
            lobby.submit_song(player.id, "https://example.com/song")

    def test_rejects_submission_over_configured_limit(self):
        lobby = GameLobby(songs_per_player=1)
        player = lobby.add_player("Rafa")
        lobby.submit_song(player.id, "spotify:track:" + TRACK_ID)

        with self.assertRaises(ValueError):
            lobby.submit_song(player.id, "spotify:track:" + TRACK_ID)

    def test_song_count_locks_after_first_submission(self):
        lobby = GameLobby()
        player = lobby.add_player("Rafa")
        lobby.submit_song(player.id, "spotify:track:" + TRACK_ID)

        with self.assertRaises(ValueError):
            lobby.set_songs_per_player(3)

    def test_start_requires_two_players_with_complete_submissions(self):
        lobby = GameLobby(songs_per_player=1)
        first_player = lobby.add_player("Rafa")
        lobby.submit_song(first_player.id, "spotify:track:" + TRACK_ID)

        with self.assertRaises(ValueError):
            lobby.start_game()

        second_player = lobby.add_player("Bia")
        with self.assertRaises(ValueError):
            lobby.start_game()

        lobby.submit_song(second_player.id, "spotify:track:" + TRACK_ID)
        self.assertTrue(lobby.can_start)

    def test_start_shuffles_all_submissions_and_closes_lobby(self):
        lobby = GameLobby(songs_per_player=1)
        first_player = lobby.add_player("Rafa")
        second_player = lobby.add_player("Bia")
        first = lobby.submit_song(first_player.id, "spotify:track:" + TRACK_ID)
        second = lobby.submit_song(second_player.id, "spotify:track:" + TRACK_ID)

        with patch("quale_a_musica.game.random.shuffle", side_effect=lambda items: None):
            first_in_playlist = lobby.start_game()

        self.assertEqual(lobby.phase, "playing")
        self.assertEqual({song.id for song in lobby.playlist}, {first.id, second.id})
        self.assertEqual(lobby.snapshot(set())["current_leader_id"], first_in_playlist.player_id)
        with self.assertRaises(ValueError):
            lobby.add_player("Kai")
        with self.assertRaises(ValueError):
            lobby.submit_song(first_player.id, "spotify:track:" + TRACK_ID)

    def test_only_current_leader_can_start_or_finish_round(self):
        lobby = GameLobby(songs_per_player=1)
        first_player = lobby.add_player("Rafa")
        second_player = lobby.add_player("Bia")
        lobby.submit_song(first_player.id, "spotify:track:" + TRACK_ID)
        lobby.submit_song(second_player.id, "spotify:track:" + TRACK_ID)
        with patch("quale_a_musica.game.random.shuffle", side_effect=lambda items: None):
            current_song = lobby.start_game()
        leader_id = current_song.player_id
        other_player_id = second_player.id if leader_id == first_player.id else first_player.id

        with self.assertRaises(ValueError):
            lobby.start_round(other_player_id)
        lobby.start_round(leader_id)
        lobby.start_round(leader_id)
        self.assertEqual(lobby.snapshot(set())["round_status"], "playing")

        with self.assertRaises(ValueError):
            lobby.finish_round(other_player_id)
        lobby.finish_round(leader_id)
        self.assertEqual(lobby.snapshot(set())["round_status"], "finished")
        with self.assertRaises(ValueError):
            lobby.start_round(leader_id)

    def test_leader_can_skip_a_round_when_playback_fails(self):
        lobby = GameLobby(songs_per_player=1)
        first_player = lobby.add_player("Rafa")
        second_player = lobby.add_player("Bia")
        lobby.submit_song(first_player.id, "spotify:track:" + TRACK_ID)
        lobby.submit_song(second_player.id, "spotify:track:" + TRACK_ID)
        with patch("quale_a_musica.game.random.shuffle", side_effect=lambda items: None):
            leader = lobby.start_game().player_id

        lobby.finish_round(leader)

        self.assertEqual(lobby.snapshot(set())["round_status"], "finished")

    def test_guess_queue_and_withdrawal_states_are_ordered_and_reversible(self):
        lobby = GameLobby(songs_per_player=1)
        players = [lobby.add_player(name) for name in ("Rafa", "Bia", "Kai")]
        for player in players:
            lobby.submit_song(player.id, "spotify:track:" + TRACK_ID)
        with patch("quale_a_musica.game.random.shuffle", side_effect=lambda items: None):
            leader = lobby.start_game().player_id
        guessers = [player for player in players if player.id != leader]
        lobby.start_round(leader)

        lobby.register_guess(guessers[0].id)
        lobby.register_guess(guessers[1].id)
        lobby.register_guess(guessers[0].id)
        self.assertEqual(lobby.snapshot(set())["guess_queue"], [
            guessers[0].id,
            guessers[1].id,
        ])

        lobby.withdraw_from_round(guessers[0].id)
        snapshot = lobby.snapshot(set())
        self.assertEqual(snapshot["guess_queue"], [guessers[1].id])
        self.assertEqual(snapshot["withdrawn_player_ids"], [guessers[0].id])

        lobby.register_guess(guessers[0].id)
        snapshot = lobby.snapshot(set())
        self.assertEqual(snapshot["guess_queue"], [guessers[1].id, guessers[0].id])
        self.assertEqual(snapshot["withdrawn_player_ids"], [])
        self.assertEqual(snapshot["awaiting_guess_ids"], [])

    def test_guess_actions_require_active_round_and_exclude_leader(self):
        lobby = GameLobby(songs_per_player=1)
        first_player = lobby.add_player("Rafa")
        second_player = lobby.add_player("Bia")
        lobby.submit_song(first_player.id, "spotify:track:" + TRACK_ID)
        lobby.submit_song(second_player.id, "spotify:track:" + TRACK_ID)
        with patch("quale_a_musica.game.random.shuffle", side_effect=lambda items: None):
            leader = lobby.start_game().player_id
        non_leader = second_player.id if leader == first_player.id else first_player.id

        with self.assertRaises(ValueError):
            lobby.register_guess(non_leader)
        lobby.start_round(leader)
        with self.assertRaises(ValueError):
            lobby.register_guess(leader)
        lobby.finish_round(leader)
        with self.assertRaises(ValueError):
            lobby.withdraw_from_round(non_leader)


if __name__ == "__main__":
    unittest.main()
