from dataclasses import dataclass, field
import random
from uuid import uuid4

from .spotify import extract_track_uri


DEFAULT_SONGS_PER_PLAYER = 5
DEFAULT_POINTS_ARTIST = 1
DEFAULT_POINTS_TITLE = 1
DEFAULT_POINTS_BOTH = 3
DEFAULT_PLAYBACK_START = "beginning"
PLAYBACK_START_OPTIONS = ("beginning", "random")
MAX_PLAYER_NAME_LENGTH = 32


@dataclass(slots=True)
class SongSubmission:
    id: str
    player_id: str
    track_uri: str
    artist: str = ""
    title: str = ""


@dataclass(slots=True)
class Player:
    id: str
    name: str
    songs: list[SongSubmission] = field(default_factory=list)
    score: int = 0

    @property
    def songs_submitted(self) -> int:
        return len(self.songs)


@dataclass(slots=True)
class RoundResult:
    song_id: str
    artist_player_id: str | None
    title_player_id: str | None
    points_by_player: dict[str, int]


@dataclass(slots=True)
class GameLobby:
    songs_per_player: int = DEFAULT_SONGS_PER_PLAYER
    points_artist: int = DEFAULT_POINTS_ARTIST
    points_title: int = DEFAULT_POINTS_TITLE
    points_both: int = DEFAULT_POINTS_BOTH
    playback_start: str = DEFAULT_PLAYBACK_START
    players: dict[str, Player] = field(default_factory=dict)
    phase: str = "collecting"
    setup_confirmed: bool = False
    playlist: list[SongSubmission] = field(default_factory=list)
    round_index: int = 0
    round_status: str = "waiting"
    guess_queue: list[str] = field(default_factory=list)
    withdrawn_player_ids: list[str] = field(default_factory=list)
    round_results: dict[str, RoundResult] = field(default_factory=dict)
    last_round_result: RoundResult | None = None
    finish_reason: str | None = None

    def add_player(self, name: str) -> Player:
        if self.phase != "collecting":
            raise ValueError("A partida já começou; não é possível entrar.")
        if not isinstance(name, str):
            raise ValueError("Informe um nome válido.")

        normalized_name = name.strip()
        if not normalized_name:
            raise ValueError("O nome não pode ficar vazio.")
        if len(normalized_name) > MAX_PLAYER_NAME_LENGTH:
            raise ValueError(
                "O nome deve ter no máximo {} caracteres.".format(MAX_PLAYER_NAME_LENGTH)
            )
        if self.find_player_by_name(normalized_name) is not None:
            raise ValueError("Já existe um jogador com esse nome.")

        player = Player(id=uuid4().hex, name=normalized_name)
        self.players[player.id] = player
        return player

    def find_player_by_name(self, name: str) -> Player | None:
        normalized_name = name.strip().casefold()
        return next(
            (
                player
                for player in self.players.values()
                if player.name.casefold() == normalized_name
            ),
            None,
        )

    def remove_player(self, player_id: str) -> Player:
        player = self.players.get(player_id)
        if player is None:
            raise ValueError("Jogador não encontrado.")

        old_playlist = self.playlist[:]
        current_submission = self.current_submission
        removed_current_submission = (
            current_submission is not None
            and current_submission.player_id == player_id
        )
        self.players.pop(player_id)
        self.playlist = [
            submission
            for submission in old_playlist
            if submission.player_id != player_id
        ]
        self.guess_queue = [
            guesser_id for guesser_id in self.guess_queue if guesser_id != player_id
        ]
        self.withdrawn_player_ids = [
            withdrawn_id
            for withdrawn_id in self.withdrawn_player_ids
            if withdrawn_id != player_id
        ]
        remaining_song_ids = {submission.id for submission in self.playlist}
        self.round_results = {
            song_id: result
            for song_id, result in self.round_results.items()
            if song_id in remaining_song_ids
        }
        for result in self.round_results.values():
            if result.artist_player_id == player_id:
                result.artist_player_id = None
            if result.title_player_id == player_id:
                result.title_player_id = None
            result.points_by_player.pop(player_id, None)
        if (
            self.last_round_result is not None
            and self.last_round_result.song_id not in self.round_results
        ):
            self.last_round_result = None

        if self.phase == "playing":
            if removed_current_submission:
                next_submission = next(
                    (
                        submission
                        for submission in old_playlist[self.round_index + 1 :]
                        if submission.player_id != player_id
                    ),
                    None,
                )
                self.guess_queue.clear()
                self.withdrawn_player_ids.clear()
                if next_submission is None:
                    self.round_index = len(self.playlist)
                    self.phase = "finished"
                    self.round_status = "finished"
                    self.finish_reason = "all_songs_played"
                else:
                    self.round_index = self.playlist.index(next_submission)
                    self.round_status = "waiting"
            elif current_submission is not None:
                self.round_index = self.playlist.index(current_submission)
        elif self.phase == "finished":
            self.round_index = sum(
                submission.player_id != player_id
                for submission in old_playlist[: self.round_index]
            )

        return player

    def set_songs_per_player(self, amount: int) -> None:
        if self.phase != "collecting":
            raise ValueError("A quantidade não pode ser alterada depois do início.")
        if isinstance(amount, bool) or not isinstance(amount, int) or amount < 1:
            raise ValueError("A quantidade de músicas deve ser um inteiro positivo.")
        if (
            any(player.songs for player in self.players.values())
            and amount != self.songs_per_player
        ):
            raise ValueError("A quantidade não pode mudar depois do primeiro envio.")
        if self.songs_per_player != amount:
            self.setup_confirmed = False
        self.songs_per_player = amount

    def set_scoring_points(
        self,
        points_artist: int,
        points_title: int,
        points_both: int,
    ) -> None:
        if self.phase != "collecting":
            raise ValueError("A pontuação não pode ser alterada depois do início.")
        values = (points_artist, points_title, points_both)
        if any(
            isinstance(value, bool) or not isinstance(value, int) or value < 0
            for value in values
        ):
            raise ValueError("Os pontos devem ser inteiros não negativos.")
        if (
            any(player.songs for player in self.players.values())
            and values != (self.points_artist, self.points_title, self.points_both)
        ):
            raise ValueError("A pontuação não pode mudar depois do primeiro envio.")
        if values != (self.points_artist, self.points_title, self.points_both):
            self.setup_confirmed = False
        self.points_artist = points_artist
        self.points_title = points_title
        self.points_both = points_both

    def set_playback_start(self, playback_start: str) -> None:
        if self.phase != "collecting":
            raise ValueError("O início da reprodução não pode mudar depois do início.")
        if playback_start not in PLAYBACK_START_OPTIONS:
            raise ValueError("Escolha um início de reprodução válido.")
        if (
            any(player.songs for player in self.players.values())
            and playback_start != self.playback_start
        ):
            raise ValueError("O início da reprodução não pode mudar depois do primeiro envio.")
        if playback_start != self.playback_start:
            self.setup_confirmed = False
        self.playback_start = playback_start

    def confirm_setup(self) -> None:
        if self.phase != "collecting":
            raise ValueError("As configurações só podem ser confirmadas antes da partida.")
        if self.songs_per_player < 1:
            raise ValueError("A quantidade de músicas deve ser um inteiro positivo.")
        if any(
            isinstance(value, bool) or not isinstance(value, int) or value < 0
            for value in (self.points_artist, self.points_title, self.points_both)
        ):
            raise ValueError("Os pontos devem ser inteiros não negativos.")
        if self.playback_start not in PLAYBACK_START_OPTIONS:
            raise ValueError("Escolha um início de reprodução válido.")
        self.setup_confirmed = True

    def invalidate_setup(self) -> None:
        self.setup_confirmed = False

    def submit_song(self, player_id: str, link: str) -> SongSubmission:
        if self.phase != "collecting":
            raise ValueError("O envio de músicas foi encerrado.")
        if not self.setup_confirmed:
            raise ValueError("O computador ainda não confirmou as configurações da partida.")
        player = self.players.get(player_id)
        if player is None:
            raise ValueError("Jogador não encontrado.")
        if player.songs_submitted >= self.songs_per_player:
            raise ValueError("Você já enviou todas as músicas desta partida.")

        track_uri = extract_track_uri(link)
        submission = SongSubmission(
            id=uuid4().hex,
            player_id=player.id,
            track_uri=track_uri,
        )
        player.songs.append(submission)
        return submission

    def remove_song(self, player_id: str, song_id: str) -> SongSubmission:
        if self.phase != "collecting":
            raise ValueError("As músicas não podem ser removidas depois do início.")
        player = self.players.get(player_id)
        if player is None:
            raise ValueError("Jogador não encontrado.")
        submission = next(
            (song for song in player.songs if song.id == song_id),
            None,
        )
        if submission is None:
            raise ValueError("Música não encontrada.")
        player.songs.remove(submission)
        return submission

    @property
    def can_start(self) -> bool:
        return (
            self.phase == "collecting"
            and self.setup_confirmed
            and len(self.players) >= 2
            and all(
                player.songs_submitted == self.songs_per_player
                for player in self.players.values()
            )
        )

    def start_game(self) -> SongSubmission:
        if self.phase != "collecting":
            raise ValueError("A partida já foi iniciada.")
        if not self.setup_confirmed:
            raise ValueError("Confirme as configurações antes de iniciar a partida.")
        if len(self.players) < 2:
            raise ValueError("São necessários pelo menos dois jogadores.")
        if not self.can_start:
            raise ValueError("Todos os jogadores precisam enviar todas as músicas.")

        self.playlist = [
            submission
            for player in self.players.values()
            for submission in player.songs
        ]
        random.shuffle(self.playlist)
        self.round_index = 0
        self.last_round_result = None
        self.finish_reason = None
        self.phase = "playing"
        self.round_status = "waiting"
        return self.playlist[self.round_index]

    @property
    def current_submission(self) -> SongSubmission | None:
        if self.phase != "playing" or self.round_index >= len(self.playlist):
            return None
        return self.playlist[self.round_index]

    def start_round(self, player_id: str) -> SongSubmission:
        submission = self.current_submission
        if submission is None:
            raise ValueError("Não há uma rodada ativa.")
        if submission.player_id != player_id:
            raise ValueError("Somente o líder desta rodada pode iniciar a música.")
        if self.round_status == "finished":
            raise ValueError("Esta rodada já foi encerrada.")
        if self.round_status == "waiting":
            self.guess_queue.clear()
            self.withdrawn_player_ids.clear()
        self.round_status = "playing"
        return submission

    def finish_round(self, player_id: str) -> None:
        submission = self.current_submission
        if submission is None:
            raise ValueError("Não há uma rodada ativa.")
        if submission.player_id != player_id:
            raise ValueError("Somente o líder desta rodada pode encerrar a rodada.")
        if self.round_status not in ("waiting", "playing"):
            raise ValueError("Esta rodada já foi encerrada.")
        self.round_status = "finished"

    def score_round(
        self,
        leader_id: str,
        artist_player_id: str | None,
        title_player_id: str | None,
    ) -> RoundResult:
        submission = self.current_submission
        if submission is None:
            raise ValueError("Não há uma rodada ativa.")
        if submission.player_id != leader_id:
            raise ValueError("Somente o líder desta rodada pode apurar os pontos.")
        if self.round_status != "finished":
            raise ValueError("Encerre a rodada antes de apurar os pontos.")
        if submission.id in self.round_results:
            raise ValueError("Esta rodada já foi apurada.")

        for player_id in (artist_player_id, title_player_id):
            if player_id is None:
                continue
            if player_id not in self.players:
                raise ValueError("O jogador selecionado não existe.")
            if player_id == leader_id:
                raise ValueError("O líder não pode receber pontos nesta rodada.")

        points_by_player: dict[str, int] = {}
        if artist_player_id is not None and artist_player_id == title_player_id:
            points_by_player[artist_player_id] = self.points_both
        else:
            if artist_player_id is not None:
                points_by_player[artist_player_id] = self.points_artist
            if title_player_id is not None:
                points_by_player[title_player_id] = (
                    points_by_player.get(title_player_id, 0) + self.points_title
                )

        for player_id, points in points_by_player.items():
            self.players[player_id].score += points

        result = RoundResult(
            song_id=submission.id,
            artist_player_id=artist_player_id,
            title_player_id=title_player_id,
            points_by_player=points_by_player,
        )
        self.round_results[submission.id] = result
        return result

    def advance_after_scoring(self) -> None:
        submission = self.current_submission
        if submission is None:
            raise ValueError("Não há uma rodada ativa para avançar.")
        if self.round_status != "finished":
            raise ValueError("Encerre a rodada antes de avançar.")
        result = self.round_results.get(submission.id)
        if result is None:
            raise ValueError("Apure os pontos antes de avançar.")

        self.last_round_result = result
        self.round_index += 1
        self.guess_queue.clear()
        self.withdrawn_player_ids.clear()
        if self.round_index == len(self.playlist):
            self.phase = "finished"
            self.round_status = "finished"
            self.finish_reason = "all_songs_played"
        else:
            self.round_status = "waiting"

    def end_game(self) -> None:
        if self.phase != "playing":
            raise ValueError("Não há uma partida em andamento.")
        if self.round_status != "waiting":
            raise ValueError(
                "A partida só pode ser encerrada entre rodadas, antes da música começar."
            )
        self.phase = "finished"
        self.round_status = "finished"
        self.finish_reason = "ended_early"
        self.guess_queue.clear()
        self.withdrawn_player_ids.clear()

    def register_guess(self, player_id: str) -> None:
        self._validate_guess_action(player_id)
        if player_id in self.withdrawn_player_ids:
            self.withdrawn_player_ids.remove(player_id)
        if player_id not in self.guess_queue:
            self.guess_queue.append(player_id)

    def withdraw_from_round(self, player_id: str) -> None:
        self._validate_guess_action(player_id)
        if player_id in self.guess_queue:
            raise ValueError("Você já pediu para palpitar e não pode desistir.")
        if player_id not in self.withdrawn_player_ids:
            self.withdrawn_player_ids.append(player_id)

    def _validate_guess_action(self, player_id: str) -> None:
        submission = self.current_submission
        if submission is None:
            raise ValueError("Não há uma rodada ativa.")
        if self.round_status != "playing":
            raise ValueError("A rodada não está aceitando ações.")
        if player_id not in self.players:
            raise ValueError("Jogador não encontrado.")
        if submission.player_id == player_id:
            raise ValueError("O líder não participa dos palpites desta rodada.")

    def snapshot(self, connected_player_ids: set[str]) -> dict:
        current_submission = self.current_submission
        current_leader_id = (
            current_submission.player_id
            if current_submission is not None
            else None
        )
        current_result = (
            self.round_results.get(current_submission.id)
            if current_submission is not None
            else None
        )
        winner_ids = []
        if self.phase == "finished" and self.players:
            highest_score = max(player.score for player in self.players.values())
            winner_ids = [
                player.id
                for player in self.players.values()
                if player.score == highest_score
            ]

        def serialize_result(result: RoundResult | None) -> dict | None:
            if result is None:
                return None
            return {
                "song_id": result.song_id,
                "artist_player_id": result.artist_player_id,
                "title_player_id": result.title_player_id,
                "points_by_player": dict(result.points_by_player),
            }

        guessed_player_ids = set(self.guess_queue)
        withdrawn_player_ids = set(self.withdrawn_player_ids)
        return {
            "phase": self.phase,
            "round_status": self.round_status,
            "finish_reason": self.finish_reason,
            "round_number": (
                self.round_index + 1
                if current_submission is not None
                else self.round_index if self.phase == "finished" else None
            ),
            "total_rounds": (
                len(self.playlist)
                if self.phase in ("playing", "finished")
                else None
            ),
            "current_song_id": current_submission.id if current_submission is not None else None,
            "songs_per_player": self.songs_per_player,
            "points_artist": self.points_artist,
            "points_title": self.points_title,
            "points_both": self.points_both,
            "playback_start": self.playback_start,
            "setup_confirmed": self.setup_confirmed,
            "can_start": self.can_start,
            "settings_locked": any(player.songs for player in self.players.values()),
            "current_leader_id": current_leader_id,
            "winner_ids": winner_ids,
            "guess_queue": list(self.guess_queue),
            "withdrawn_player_ids": list(self.withdrawn_player_ids),
            "awaiting_guess_ids": [
                player_id
                for player_id in self.players
                if player_id != current_leader_id
                and player_id not in guessed_player_ids
                and player_id not in withdrawn_player_ids
            ],
            "round_result": serialize_result(current_result),
            "last_round_result": serialize_result(self.last_round_result),
            "players": [
                {
                    "id": player.id,
                    "name": player.name,
                    "songs_submitted": player.songs_submitted,
                    "score": player.score,
                    "connected": player.id in connected_player_ids,
                }
                for player in self.players.values()
            ],
        }
