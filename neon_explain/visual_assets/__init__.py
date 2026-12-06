"""Composition root for the visual registry. Consumers use the public port."""
from functools import lru_cache
from .contract import AssetRegistry, RegistryError, ID_PATTERN, MAX_ID_LENGTH, MAX_PAGE
from .local import LocalRegistry


@lru_cache(maxsize=1)
def registry() -> AssetRegistry:
    return LocalRegistry()
