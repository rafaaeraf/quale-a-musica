from dataclasses import dataclass, field
from uuid import uuid4


DEFAULT_SONGS_PER_PLAYER = 5
MAX_PLAYER_NAME_LENGTH = 32


@dataclass(slots=True)
class Player:
    id: str
    name: str
    songs_submitted: int = 0


@dataclass(slots=True)
class GameLobby:
    songs_per_player: int = DEFAULT_SONGS_PER_PLAYER
    players: dict[str, Player] = field(default_factory=dict)

    def add_player(self, name: str) -> Player:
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
        if isinstance(amount, bool) or not isinstance(amount, int) or amount < 1:
            raise ValueError("A quantidade de músicas deve ser um inteiro positivo.")
        self.songs_per_player = amount

    def snapshot(self, connected_player_ids: set[str]) -> dict:
        return {
            "songs_per_player": self.songs_per_player,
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
