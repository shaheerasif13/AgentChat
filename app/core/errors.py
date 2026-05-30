from __future__ import annotations


class NotFoundError(Exception):
    """Entity does not exist -> 404."""


class ForbiddenError(Exception):
    """Org isolation violation -> 403."""


class VersionConflictError(Exception):
    """Optimistic-concurrency predicate matched zero rows -> 409."""


class LLMUnavailableError(Exception):
    """The LLM call raised -> 502."""
