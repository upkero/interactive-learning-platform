"""Catalog of primitives (stories 2.3 and 2.4).

``PrimitiveCatalog`` is an immutable snapshot of the ``primitives`` table:
the membership set used as a soft filter by the widget search and the
records used by the resolver to build and validate configurations.

``PrimitiveCatalogLoader`` reads the table through ``PrimitiveRepository``
and keeps one snapshot per process. The loader is the only place that
knows how the catalog is filled; the catalog itself stays a plain value
object so that services can be tested without a database.
"""

from collections.abc import Callable, Iterable
from typing import TypeVar

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.contracts.widgets import PrimitiveRecord
from src.app.interfaces.repositories.widgets import PrimitiveRepositoryProtocol

T = TypeVar("T")


class PrimitiveCatalog:
    """Immutable membership set and records of the primitive catalog."""

    def __init__(self, items: Iterable[PrimitiveRecord | str] = ()) -> None:
        records: dict[str, PrimitiveRecord] = {}
        identifiers: set[str] = set()
        for item in items:
            if isinstance(item, str):
                identifiers.add(item)
            else:
                records[item.id] = item
                identifiers.add(item.id)
        self._records: tuple[PrimitiveRecord, ...] = tuple(records.values())
        self._ids: frozenset[str] = frozenset(identifiers)

    @classmethod
    def from_records(cls, records: Iterable[PrimitiveRecord]) -> "PrimitiveCatalog":
        return cls(records)

    @property
    def ids(self) -> frozenset[str]:
        return self._ids

    @property
    def records(self) -> tuple[PrimitiveRecord, ...]:
        return self._records

    def get(self, primitive_id: str) -> PrimitiveRecord | None:
        """Return the record of a known primitive, or ``None``."""
        for record in self._records:
            if record.id == primitive_id:
                return record
        return None

    def __contains__(self, primitive_id: object) -> bool:
        return isinstance(primitive_id, str) and primitive_id in self._ids

    def __len__(self) -> int:
        return len(self._ids)

    def __repr__(self) -> str:
        return f"PrimitiveCatalog(ids={sorted(self._ids)!r})"


class PrimitiveCatalogLoader:
    """Reads the ``primitives`` table and caches the snapshot for the process."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        primitive_repo: Callable[[AsyncSession], PrimitiveRepositoryProtocol],
    ) -> None:
        self._session_factory = session_factory
        self._primitive_repo = primitive_repo
        self._catalog: PrimitiveCatalog | None = None

    async def get(self) -> PrimitiveCatalog:
        """Return the cached snapshot, loading it from the table on first use."""
        if self._catalog is None:
            async with self._session_factory() as session:
                records = await self._primitive_repo(session).list_all()
            self._catalog = PrimitiveCatalog.from_records(records)
        return self._catalog

    async def get_primitive(self, primitive_id: str) -> PrimitiveRecord | None:
        """Return one primitive record, falling back to the table."""
        catalog = await self.get()
        record = catalog.get(primitive_id)
        if record is not None:
            return record
        async with self._session_factory() as session:
            return await self._primitive_repo(session).get(primitive_id)

    def invalidate(self) -> None:
        """Forget the cached snapshot; the next read hits the table again."""
        self._catalog = None


__all__ = ["PrimitiveCatalog", "PrimitiveCatalogLoader"]
