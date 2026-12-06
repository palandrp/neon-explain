"""Visual registry port. Metadata is JSON-compatible; artwork stays provider-side."""
from typing import Protocol

ID_PATTERN = r'^[a-z][a-z0-9-]{0,23}:[a-z0-9]+(?:-[a-z0-9]+)*$'
MAX_ID_LENGTH = 96
MAX_PAGE = 100


class RegistryError(ValueError):
    """Invalid registry request or missing asset."""


class AssetRegistry(Protocol):
    def contains(self, asset_id: str) -> bool: ...
    def get(self, asset_id: str) -> dict: ...
    def search(self, query: str = '', *, category: str = '', limit: int = 30,
               offset: int = 0) -> dict: ...
