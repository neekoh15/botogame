"""Spanish text of the defense log lines."""

from datetime import datetime

from ogame_bot.defense.model import Threat, ThreatKind
from ogame_bot.game.contracts import Coords

_KIND_NAMES = {
    ThreatKind.ATTACK: "ataque",
    ThreatKind.UNION_ATTACK: "ataque conjunto",
    ThreatKind.ESPIONAGE: "espionaje",
    ThreatKind.MISSILE: "misiles",
    ThreatKind.OTHER: "otro",
}
_UNKNOWN = "?"
SECONDS_PER_MINUTE = 60


def coords_text(coords: Coords | None) -> str:
    """`g:s:p`, or `?` when unknown."""
    if coords is None:
        return _UNKNOWN
    return f"{coords.galaxy}:{coords.system}:{coords.position}"


def countdown(seconds: float) -> str:
    """`mm:ss` (minutes are not capped); a past moment shows `00:00`."""
    minutes, secs = divmod(max(0, int(seconds)), SECONDS_PER_MINUTE)
    return f"{minutes:02d}:{secs:02d}"


def local_time(server_epoch: int) -> str:
    """Wall-clock time of a server epoch second on this machine, for display only."""
    return datetime.fromtimestamp(server_epoch).astimezone().strftime("%H:%M:%S")


def new_threat_line(threat: Threat) -> str:
    ships = threat.ship_count if threat.ship_count is not None else _UNKNOWN
    return (
        f"ATAQUE entrante: {_KIND_NAMES[threat.kind]} desde {coords_text(threat.origin)} "
        f"a {coords_text(threat.target)}, impacto {local_time(threat.arrival)} "
        f"(en {countdown(threat.seconds_to_impact)}), naves {ships}"
    )
