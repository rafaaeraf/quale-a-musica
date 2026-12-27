import re
from urllib.parse import urlparse


class InvalidTrackLink(ValueError):
    """Raised when a submitted value is not a Spotify track link or URI."""


def extract_track_uri(value: object) -> str:
    if not isinstance(value, str):
        raise InvalidTrackLink("Envie um link de faixa do Spotify.")
    value = value.strip()
    if value.startswith("spotify:track:"):
        track_id = value[len("spotify:track:"):]
    else:
        parsed = urlparse(value)
        if parsed.scheme not in ("https", "http") or parsed.hostname not in (
            "open.spotify.com",
            "www.open.spotify.com",
        ):
            raise InvalidTrackLink(
                "Use um link de faixa open.spotify.com ou um URI spotify:track."
            )
        parts = [part for part in parsed.path.split("/") if part]
        try:
            track_index = parts.index("track")
            track_id = parts[track_index + 1]
        except (ValueError, IndexError):
            raise InvalidTrackLink("O link precisa apontar para uma faixa do Spotify.")

    if not re.fullmatch(r"[A-Za-z0-9]{22}", track_id):
        raise InvalidTrackLink("O identificador da faixa no link não parece válido.")
    return "spotify:track:" + track_id
