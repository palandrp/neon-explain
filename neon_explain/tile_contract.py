"""Shared tile vocabulary and provider dispatch; independent of storage and transport."""
from dataclasses import dataclass
from typing import Callable
from .json_contract import string, integer, ValidationError
from .visual_assets.contract import ID_PATTERN, MAX_ID_LENGTH

SLUG = {**string(64), 'pattern':r'^[a-z0-9]+(?:-[a-z0-9]+)*$'}
TONE = {'type':'string','enum':['cyan','pink','blue','amber','neutral','green','red']}
ASSET_ID = {**string(MAX_ID_LENGTH), 'pattern': ID_PATTERN}
BASE = {'id':SLUG,'title':string(100),'span':integer(2,12),'tone':TONE,'icon':ASSET_ID}


@dataclass(frozen=True)
class TileModule:
    """A module owns its schema alternatives and semantic checks."""
    name: str
    variants: tuple[dict, ...]
    validate: Callable[[dict], None]
    error: type[ValueError]
    capabilities: Callable[[], dict] | None = None


class TileRegistry:
    def __init__(self, modules):
        self._modules = tuple(modules)
        self._owners = {}
        names = set()
        for module in self._modules:
            if module.name in names:
                raise ValueError('Duplicate tile module: ' + module.name)
            names.add(module.name)
            if not module.variants:
                raise ValueError('Empty tile module: ' + module.name)
            for variant in module.variants:
                kind = variant['properties']['type']['const']
                if kind in self._owners:
                    raise ValueError('Duplicate tile type: ' + kind)
                self._owners[kind] = (module, variant)

    @property
    def kinds(self):
        return tuple(self._owners)

    @property
    def variants(self):
        return [variant for _, variant in self._owners.values()]

    def _owner(self, tile):
        try:
            return self._owners[tile['type']]
        except (KeyError, TypeError) as exc:
            raise ValidationError('Unknown tile type.') from exc

    def validate(self, tile):
        """Input has already passed the selected structural schema."""
        module, _ = self._owner(tile)
        try:
            module.validate(tile)
        except module.error as exc:
            raise ValidationError(str(exc)) from exc

    def asset_references(self, tile):
        """Discover asset fields from their declared schema, not module internals."""
        _, variant = self._owner(tile)

        def walk(value, spec):
            if spec == ASSET_ID:
                yield value
            elif spec.get('type') == 'object':
                for key, field in value.items():
                    yield from walk(field, spec['properties'][key])
            elif spec.get('type') == 'array':
                for item in value:
                    yield from walk(item, spec['items'])

        yield from walk(tile, variant)

    def capabilities(self):
        return {m.name: m.capabilities() for m in self._modules if m.capabilities is not None}
