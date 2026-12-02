"""The account manifest (`paths/<universe>/account.toml`): the planner's parser, re-exported.

The planner module is the source of truth; the domain reads it through here.
"""

from ogame_bot.planner.files.manifest_file import (
    AccountManifest,
    PlanetEntry,
    load_manifest,
    parse_manifest,
)

__all__ = ["AccountManifest", "PlanetEntry", "load_manifest", "parse_manifest"]
