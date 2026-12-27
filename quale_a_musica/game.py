from dataclasses import dataclass, field
import random
from uuid import uuid4

from .spotify import extract_track_uri


DEFAULT_SONGS_PER_PLAYER = 5
MAX_PLAYER_NAME_LENGTH = 32


@dataclass(slots=True)
class SongSubmission:
    id: str
    player_id: str
    track_uri: str


@dataclass(slots=True)
class Player:
    id: str
    name: str
    songs: list[SongSubmission] = field(default_factory=list)

    @property
    def songs_submitted(self) -> int:
        return len(self.songs)


@dataclass(slots=True)
class GameLobby:
    songs_per_player: int = DEFAULT_SONGS_PER_PLAYER
    players: dict[str, Player] = field(default_factory=dict)
    phase: str = "collecting"
    playlist: list[SongSubmission] = field(default_factory=list)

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
        if any(player.name.casefold() == normalized_name.casefold()
               for player in self.players.values()):
            raise ValueError("Já existe um jogador com esse nome.")

        player = Player(id=uuid4().hex, name=normalized_name)
        self.players[player.id] = player
        return player

    def set_songs_per_player(self, amount: int) -> None:
        if self.phase != "collecting":
            raise ValueError("A quantidade não pode ser alterada depois do início.")
        if any(player.songs for player in self.players.values()):
            raise ValueError("A quantidade não pode mudar depois do primeiro envio.")
        if isinstance(amount, bool) or not isinstance(amount, int) or amount < 1:
            raise ValueError("A quantidade de músicas deve ser um inteiro positivo.")
        self.songs_per_player = amount

    def submit_song(self, player_id: str, link: str) -> SongSubmission:
        if self.phase != "collecting":
            raise ValueError("O envio de músicas foi encerrado.")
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

    @property
    def can_start(self) -> bool:
        return (
            self.phase == "collecting"
            and len(self.players) >= 2
            and all(
                player.songs_submitted == self.songs_per_player
                for player in self.players.values()
            )
        )

    def start_game(self) -> SongSubmission:
        if self.phase != "collecting":
            raise ValueError("A partida já foi iniciada.")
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
        self.phase = "playing"
        return self.playlist[0]

    def snapshot(self, connected_player_ids: set[str]) -> dict:
        current_leader_id = (
            self.playlist[0].player_id
            if self.phase == "playing" and self.playlist
            else None
        )
        return {
            "phase": self.phase,
            "songs_per_player": self.songs_per_player,
            "can_start": self.can_start,
            "settings_locked": any(player.songs for player in self.players.values()),
            "current_leader_id": current_leader_id,
            "players": [
                {
                    "id": player.id,
                    "name": player.name,
                    "songs_submitted": player.songs_submitted,
                    "connected": player.id in connected_player_ids,
                }
                for player in self.players.values()
            ],
        }
