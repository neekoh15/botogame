"""Catalog keys of the ships the bot builds and sends on expeditions."""

EXPLORER = "explorer"
CARGO_LARGE = "transporterLarge"
CARGO_SMALL = "transporterSmall"
CARGO_KEYS = (CARGO_LARGE, CARGO_SMALL)
"""Cargo ships by preference: large first."""
HYPERSPACE_TECH = "hyperspaceTechnology"
FORBIDDEN_BUILD_KEYS = frozenset(
    {
        "fighterLight",
        "fighterHeavy",
        "cruiser",
        "battleship",
        "interceptor",
        "bomber",
        "destroyer",
        "deathstar",
        "reaper",
        "espionageProbe",
    }
)
"""Combat ships and probes: the bot never builds them on its own, whatever the sinks list says."""
