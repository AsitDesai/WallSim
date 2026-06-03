"""Entity diff — compare two sets of entity names and classify changes.

Used by the profile_updater to decide which agent profiles need
to be updated after new documents are ingested into the graph.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class EntityDiff:
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)

    @property
    def has_changes(self) -> bool:
        return bool(self.added or self.removed)

    def summary(self) -> str:
        return (
            f"EntityDiff: +{len(self.added)} added, "
            f"-{len(self.removed)} removed, "
            f"={len(self.unchanged)} unchanged"
        )


def diff_entities(before: set[str], after: set[str]) -> EntityDiff:
    """Return the diff between two sets of entity names."""
    return EntityDiff(
        added=sorted(after - before),
        removed=sorted(before - after),
        unchanged=sorted(before & after),
    )
