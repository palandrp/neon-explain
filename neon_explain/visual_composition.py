"""Application composition root for tile providers and capability discovery."""
from . import basic_tiles, charts, diagrams
from .json_contract import ValidationError
from .tile_contract import BASE, SLUG, TONE, ASSET_ID, TileModule, TileRegistry

TILES = TileRegistry((
    TileModule('basic', tuple(basic_tiles.VARIANTS), basic_tiles.validate, ValidationError),
    TileModule('diagrams', tuple(diagrams.variants(BASE, SLUG, TONE, ASSET_ID)),
               diagrams.validate, diagrams.DiagramError, diagrams.capabilities),
    TileModule('charts', tuple(charts.variants(BASE, TONE)),
               charts.validate, charts.ChartError, charts.capabilities),
))


def capabilities():
    modules = TILES.capabilities()
    return {'registry_contract': 1, 'tile_types': list(TILES.kinds),
            'asset_reference': ASSET_ID,
            'placements': {'tile': 'icon', 'list/flow/levels item': 'icon',
                           'diagram node': 'icon', 'table cell': 'cell_icons: [{row,column,icons:[id],labels:[exact cell substring]}]; labels optional, pair each icon with its unique text'},
            'appearance': 'Semantic icons inherit tone; brand icons use their registered color. Use adjacent text labels.',
            'discovery': ['search_assets', 'get_asset'],
            'chart_types': modules['charts']['chart_types'], **modules}
