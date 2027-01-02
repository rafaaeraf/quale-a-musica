import unittest
from unittest.mock import patch

from quale_a_musica.game import (
    DEFAULT_PLAYBACK_START,
    DEFAULT_SONGS_PER_PLAYER,
    GameLobby,
)
from quale_a_musica.spotify import InvalidTrackLink


TRACK_ID = "4iV5W9uYEdYUVa79Axb7Rh"


def configured_lobby(songs_per_player: int = DEFAULT_SONGS_PER_PLAYER) -> GameLobby:
    lobby = GameLobby(songs_per_player=songs_per_player)
    lobby.confirm_setup()
    return lobby


class GameLobbyTests(unittest.TestCase):
    def test_starts_with_default_song_count_and_no_players(self):
        lobby = GameLobby()

        self.assertEqual(lobby.songs_per_player, DEFAULT_SONGS_PER_PLAYER)
        self.assertEqual(lobby.playback_start, DEFAULT_PLAYBACK_START)
        self.assertFalse(lobby.setup_confirmed)
        self.assertEqual(lobby.snapshot(set())["players"], [])

    def test_playback_start_can_be_changed_and_invalidates_setup(self):
        lobby = configured_lobby()

        lobby.set_playback_start("random")

        self.assertEqual(lobby.playback_start, "random")
        self.assertEqual(lobby.snapshot(set())["playback_start"], "random")
        self.assertFalse(lobby.setup_confirmed)
        lobby.confirm_setup()
        lobby.set_playback_start("random")
        self.assertTrue(lobby.setup_confirmed)

    def test_playback_start_rejects_unknown_mode(self):
        with self.assertRaisesRegex(ValueError, "início de reprodução válido"):
            GameLobby().set_playback_start("middle")

    def test_playback_start_cannot_change_after_first_song_submission(self):
        lobby = configured_lobby(songs_per_player=1)
        player = lobby.add_player("Rafa")
        lobby.submit_song(player.id, "spotify:track:" + TRACK_ID)

        with self.assertRaisesRegex(ValueError, "primeiro envio"):
            lobby.set_playback_start("random")

    def test_songs_cannot_be_submitted_before_setup_is_confirmed(self):
        lobby = GameLobby(songs_per_player=1)
        player = lobby.add_player("Rafa")

        with self.assertRaisesRegex(ValueError, "não confirmou"):
            lobby.submit_song(player.id, "spotify:track:" + TRACK_ID)

        self.assertFalse(lobby.can_start)
        lobby.confirm_setup()
        lobby.submit_song(player.id, "spotify:track:" + TRACK_ID)
        self.assertEqual(player.songs_submitted, 1)

    def test_add_player_normalizes_name_and_creates_empty_submission_count(self):
        lobby = configured_lobby()

        player = lobby.add_player("  Rafa  ")

        self.assertEqual(player.name, "Rafa")
        self.assertEqual(player.songs_submitted, 0)
        self.assertTrue(player.id)

    def test_rejects_empty_or_duplicate_player_names(self):
        lobby = configured_lobby()
        lobby.add_player("Rafa")

        for name in (" ", "rafa"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                lobby.add_player(name)

    def test_rejects_player_names_longer_than_32_characters(self):
        with self.assertRaises(ValueError):
            GameLobby().add_player("x" * 33)

    def test_updates_song_count_only_to_positive_integers(self):
        lobby = configured_lobby()

        lobby.set_songs_per_player(7)
        self.assertEqual(lobby.songs_per_player, 7)
        for invalid_amount in (0, -1, True, 1.5):
            with self.subTest(amount=invalid_amount), self.assertRaises(ValueError):
                lobby.set_songs_per_player(invalid_amount)

    def test_snapshot_marks_connected_players(self):
        lobby = configured_lobby()
        player = lobby.add_player("Rafa")

        snapshot = lobby.snapshot({player.id})

        self.assertTrue(snapshot["players"][0]["connected"])
        self.assertFalse(lobby.snapshot(set())["players"][0]["connected"])

    def test_submits_spotify_track_and_keeps_link_out_of_public_snapshot(self):
        lobby = configured_lobby(songs_per_player=1)
        player = lobby.add_player("Rafa")

        submission = lobby.submit_song(
            player.id,
            "https://open.spotify.com/track/{}?si=abc".format(TRACK_ID),
        )

        self.assertEqual(submission.track_uri, "spotify:track:" + TRACK_ID)
        self.assertEqual(player.songs_submitted, 1)
        self.assertNotIn("songs", lobby.snapshot(set())["players"][0])

    def test_accepts_duplicate_tracks_as_independent_submissions(self):
        lobby = configured_lobby(songs_per_player=2)
        player = lobby.add_player("Rafa")
        link = "spotify:track:" + TRACK_ID

        first = lobby.submit_song(player.id, link)
        second = lobby.submit_song(player.id, link)

        self.assertNotEqual(first.id, second.id)
        self.assertEqual(first.track_uri, second.track_uri)
        self.assertEqual(player.songs_submitted, 2)

    def test_removes_only_the_selected_song_while_collecting(self):
        lobby = configured_lobby(songs_per_player=2)
        player = lobby.add_player("Rafa")
        first = lobby.submit_song(player.id, "spotify:track:" + TRACK_ID)
        second = lobby.submit_song(player.id, "spotify:track:" + TRACK_ID)

        removed = lobby.remove_song(player.id, first.id)

        self.assertIs(removed, first)
        self.assertEqual(player.songs, [second])
        self.assertEqual(player.songs_submitted, 1)

        with self.assertRaisesRegex(ValueError, "Música não encontrada"):
            lobby.remove_song(player.id, first.id)
        with self.assertRaisesRegex(ValueError, "Jogador não encontrado"):
            lobby.remove_song("missing-player", second.id)

    def test_cannot_remove_song_after_game_starts(self):
        lobby = configured_lobby(songs_per_player=1)
        first_player = lobby.add_player("Rafa")
        second_player = lobby.add_player("Bia")
        first_song = lobby.submit_song(first_player.id, "spotify:track:" + TRACK_ID)
        lobby.submit_song(second_player.id, "spotify:track:" + TRACK_ID)
        with patch("quale_a_musica.game.random.shuffle", side_effect=lambda items: None):
            lobby.start_game()

        with self.assertRaisesRegex(ValueError, "depois do início"):
            lobby.remove_song(first_player.id, first_song.id)

    def test_rejects_invalid_track_link(self):
        lobby = configured_lobby()
        player = lobby.add_player("Rafa")

        with self.assertRaises(InvalidTrackLink):
            lobby.submit_song(player.id, "https://example.com/song")

    def test_rejects_submission_over_configured_limit(self):
        lobby = configured_lobby(songs_per_player=1)
        player = lobby.add_player("Rafa")
        lobby.submit_song(player.id, "spotify:track:" + TRACK_ID)

        with self.assertRaises(ValueError):
            lobby.submit_song(player.id, "spotify:track:" + TRACK_ID)

    def test_song_count_locks_after_first_submission(self):
        lobby = configured_lobby()
        player = lobby.add_player("Rafa")
        lobby.submit_song(player.id, "spotify:track:" + TRACK_ID)

        with self.assertRaises(ValueError):
            lobby.set_songs_per_player(3)

    def test_existing_rules_can_be_resaved_to_reconfirm_after_song_submission(self):
        lobby = configured_lobby(songs_per_player=2)
        player = lobby.add_player("Rafa")
        lobby.submit_song(player.id, "spotify:track:" + TRACK_ID)

        lobby.set_songs_per_player(2)
        lobby.set_scoring_points(1, 1, 3)

        self.assertTrue(lobby.setup_confirmed)

    def test_start_requires_two_players_with_complete_submissions(self):
        lobby = configured_lobby(songs_per_player=1)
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
        lobby = configured_lobby(songs_per_player=1)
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
        lobby = configured_lobby(songs_per_player=1)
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
        lobby = configured_lobby(songs_per_player=1)
        first_player = lobby.add_player("Rafa")
        second_player = lobby.add_player("Bia")
        lobby.submit_song(first_player.id, "spotify:track:" + TRACK_ID)
        lobby.submit_song(second_player.id, "spotify:track:" + TRACK_ID)
        with patch("quale_a_musica.game.random.shuffle", side_effect=lambda items: None):
            leader = lobby.start_game().player_id

        lobby.finish_round(leader)

        self.assertEqual(lobby.snapshot(set())["round_status"], "finished")

    def test_guess_queue_and_withdrawal_states_keep_guessers_from_withdrawing(self):
        lobby = configured_lobby(songs_per_player=1)
        players = [lobby.add_player(name) for name in ("Rafa", "Bia", "Kai")]
        for player in players:
            lobby.submit_song(player.id, "spotify:track:" + TRACK_ID)
        with patch("quale_a_musica.game.random.shuffle", side_effect=lambda items: None):
            leader = lobby.start_game().player_id
        guessers = [player for player in players if player.id != leader]
        lobby.start_round(leader)

        lobby.register_guess(guessers[0].id)
        lobby.register_guess(guessers[0].id)
        self.assertEqual(lobby.snapshot(set())["guess_queue"], [guessers[0].id])

        with self.assertRaisesRegex(ValueError, "não pode desistir"):
            lobby.withdraw_from_round(guessers[0].id)
        self.assertEqual(lobby.snapshot(set())["guess_queue"], [guessers[0].id])

        lobby.withdraw_from_round(guessers[1].id)
        snapshot = lobby.snapshot(set())
        self.assertEqual(snapshot["guess_queue"], [guessers[0].id])
        self.assertEqual(snapshot["withdrawn_player_ids"], [guessers[1].id])

        lobby.register_guess(guessers[1].id)
        snapshot = lobby.snapshot(set())
        self.assertEqual(snapshot["guess_queue"], [guessers[0].id, guessers[1].id])
        self.assertEqual(snapshot["withdrawn_player_ids"], [])
        with self.assertRaisesRegex(ValueError, "não pode desistir"):
            lobby.withdraw_from_round(guessers[0].id)
        self.assertEqual(snapshot["awaiting_guess_ids"], [])

    def test_removing_player_drops_their_songs_and_skips_them_as_current_leader(self):
        lobby = configured_lobby(songs_per_player=1)
        players = [lobby.add_player(name) for name in ("Rafa", "Bia", "Kai")]
        for player in players:
            lobby.submit_song(player.id, "spotify:track:" + TRACK_ID)
        with patch("quale_a_musica.game.random.shuffle", side_effect=lambda items: None):
            lobby.start_game()
        removed_player = players[0]
        next_leader = players[1]

        removed = lobby.remove_player(removed_player.id)

        self.assertIs(removed, removed_player)
        self.assertNotIn(removed_player.id, lobby.players)
        self.assertEqual(len(lobby.playlist), 2)
        self.assertEqual(lobby.current_submission.player_id, next_leader.id)
        self.assertEqual(lobby.round_status, "waiting")
        self.assertEqual(lobby.snapshot(set())["current_leader_id"], next_leader.id)

    def test_removing_last_future_song_finishes_the_game(self):
        lobby = configured_lobby(songs_per_player=1)
        first = lobby.add_player("Rafa")
        second = lobby.add_player("Bia")
        lobby.submit_song(first.id, "spotify:track:" + TRACK_ID)
        lobby.submit_song(second.id, "spotify:track:" + TRACK_ID)
        with patch("quale_a_musica.game.random.shuffle", side_effect=lambda items: None):
            lobby.start_game()
        lobby.remove_player(first.id)
        lobby.start_round(second.id)
        lobby.finish_round(second.id)
        result = lobby.score_round(second.id, None, None)
        lobby.advance_after_scoring()
        self.assertEqual(result.points_by_player, {})

        removed = lobby.remove_player(second.id)

        self.assertEqual(removed.id, second.id)
        self.assertEqual(lobby.phase, "finished")
        self.assertEqual(lobby.playlist, [])
        self.assertIsNone(lobby.current_submission)

    def test_guess_actions_require_active_round_and_exclude_leader(self):
        lobby = configured_lobby(songs_per_player=1)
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

    def test_scoring_points_can_be_configured_before_the_first_submission(self):
        lobby = configured_lobby()

        lobby.set_scoring_points(2, 4, 7)

        self.assertEqual(
            (lobby.points_artist, lobby.points_title, lobby.points_both),
            (2, 4, 7),
        )
        self.assertEqual(
            (GameLobby().points_artist, GameLobby().points_title, GameLobby().points_both),
            (1, 1, 3),
        )

    def test_score_round_awards_distinct_winners_and_prevents_duplicate_scoring(self):
        lobby, leader_id, eligible_ids = self._finished_scoring_round()

        result = lobby.score_round(leader_id, eligible_ids[0], eligible_ids[1])

        self.assertEqual(result.points_by_player, {
            eligible_ids[0]: 1,
            eligible_ids[1]: 1,
        })
        self.assertEqual(lobby.players[eligible_ids[0]].score, 1)
        self.assertEqual(lobby.players[eligible_ids[1]].score, 1)
        with self.assertRaises(ValueError):
            lobby.score_round(leader_id, eligible_ids[0], eligible_ids[1])
        self.assertEqual(lobby.players[eligible_ids[0]].score, 1)

    def test_same_player_gets_configured_combined_points_not_individual_sum(self):
        lobby, leader_id, eligible_ids = self._finished_scoring_round()
        lobby.points_artist = 2
        lobby.points_title = 4
        lobby.points_both = 7

        result = lobby.score_round(leader_id, eligible_ids[0], eligible_ids[0])

        self.assertEqual(result.points_by_player, {eligible_ids[0]: 7})
        self.assertEqual(lobby.players[eligible_ids[0]].score, 7)

    def test_score_round_rejects_leader_and_unknown_player_but_accepts_nobody(self):
        lobby, leader_id, eligible_ids = self._finished_scoring_round()

        with self.assertRaises(ValueError):
            lobby.score_round(leader_id, leader_id, eligible_ids[0])
        with self.assertRaises(ValueError):
            lobby.score_round(leader_id, "missing-player", None)
        result = lobby.score_round(leader_id, None, None)

        self.assertEqual(result.points_by_player, {})
        self.assertTrue(all(player.score == 0 for player in lobby.players.values()))

    def test_scoring_advances_to_next_leader_and_finishes_with_tied_winners(self):
        lobby, leader_id, _ = self._finished_scoring_round()
        next_leader_id = lobby.playlist[1].player_id

        with self.assertRaises(ValueError):
            lobby.advance_after_scoring()
        lobby.score_round(leader_id, None, None)
        lobby.advance_after_scoring()

        next_state = lobby.snapshot(set())
        self.assertEqual(next_state["phase"], "playing")
        self.assertEqual(next_state["round_number"], 2)
        self.assertEqual(next_state["round_status"], "waiting")
        self.assertEqual(next_state["current_leader_id"], next_leader_id)
        self.assertIsNotNone(next_state["last_round_result"])

        while lobby.current_submission is not None:
            current_leader_id = lobby.current_submission.player_id
            lobby.finish_round(current_leader_id)
            lobby.score_round(current_leader_id, None, None)
            lobby.advance_after_scoring()

        final_state = lobby.snapshot(set())
        self.assertEqual(final_state["phase"], "finished")
        self.assertEqual(final_state["round_number"], 3)
        self.assertEqual(final_state["total_rounds"], 3)
        self.assertEqual(
            set(final_state["winner_ids"]),
            set(lobby.players),
        )
        self.assertEqual(final_state["finish_reason"], "all_songs_played")

    def test_end_game_between_rounds_preserves_scores_and_selects_winners(self):
        lobby = configured_lobby(songs_per_player=1)
        first_player = lobby.add_player("Rafa")
        second_player = lobby.add_player("Bia")
        for player in (first_player, second_player):
            lobby.submit_song(player.id, "spotify:track:" + TRACK_ID)
        with patch("quale_a_musica.game.random.shuffle", side_effect=lambda items: None):
            leader_id = lobby.start_game().player_id

        guesser_id = second_player.id if leader_id == first_player.id else first_player.id
        lobby.finish_round(leader_id)
        lobby.score_round(leader_id, guesser_id, guesser_id)
        lobby.advance_after_scoring()

        lobby.end_game()

        state = lobby.snapshot(set())
        self.assertEqual(state["phase"], "finished")
        self.assertEqual(state["finish_reason"], "ended_early")
        self.assertEqual(state["round_status"], "finished")
        self.assertEqual(state["winner_ids"], [guesser_id])
        self.assertEqual(lobby.players[guesser_id].score, 3)

    def test_end_game_is_rejected_before_start_and_during_active_round(self):
        lobby = configured_lobby(songs_per_player=1)
        with self.assertRaises(ValueError):
            lobby.end_game()

        first_player = lobby.add_player("Rafa")
        second_player = lobby.add_player("Bia")
        for player in (first_player, second_player):
            lobby.submit_song(player.id, "spotify:track:" + TRACK_ID)
        with patch("quale_a_musica.game.random.shuffle", side_effect=lambda items: None):
            leader_id = lobby.start_game().player_id
        lobby.start_round(leader_id)

        with self.assertRaises(ValueError):
            lobby.end_game()
        self.assertEqual(lobby.phase, "playing")

    def _finished_scoring_round(self):
        lobby = configured_lobby(songs_per_player=1)
        players = [lobby.add_player(name) for name in ("Rafa", "Bia", "Kai")]
        for player in players:
            lobby.submit_song(player.id, "spotify:track:" + TRACK_ID)
        with patch("quale_a_musica.game.random.shuffle", side_effect=lambda items: None):
            leader_id = lobby.start_game().player_id
        lobby.finish_round(leader_id)
        eligible_ids = [player.id for player in players if player.id != leader_id]
        return lobby, leader_id, eligible_ids


if __name__ == "__main__":
    unittest.main()
