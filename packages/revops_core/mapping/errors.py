"""Errors raised by the BUILD 3 mapping layer."""

from __future__ import annotations


class MappingError(Exception):
    """A programmatic mapping request could not be honored (e.g. an
    override referencing a column that doesn't exist in the source)."""
