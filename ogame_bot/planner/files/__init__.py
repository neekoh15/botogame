"""Readers and writers of the planner's data files (TOML for humans, JSON for machines).

Formats are documented in `ogame_bot/planner/README.md`. Parsing is separated from file access
(`parse_*` take text, `load_*` read a file) so it can be tested without disk. Every malformed
input raises `DataFileError`.
"""
