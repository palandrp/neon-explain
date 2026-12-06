"""List, table, flow and maturity tile contracts."""
from .json_contract import obj, arr, string, integer, ValidationError
from .tile_contract import BASE, TONE, ASSET_ID

ITEM = obj({'label':string(80), 'body':string(360,0), 'tone':TONE, 'icon':ASSET_ID}, ['label','body','tone'])
CELL_ICONS = obj({'row':integer(0,9),'column':integer(0,3),'icons':arr(ASSET_ID,1,6),
                  'labels':arr(string(80),1,6)}, ['row','column','icons'])

def tile_variant(kind, **fields):
    props={**BASE,'type':{'const':kind},**fields}
    return obj(props,[key for key in props if key not in ('icon','cell_icons')])
VARIANTS = [
    tile_variant('list',items=arr(ITEM,1,10)),
    tile_variant('table',headers=arr(string(60),2,4),rows=arr(arr(string(240,0),2,4),1,10),cell_icons=arr(CELL_ICONS,0,40)),
    tile_variant('flow',items=arr(ITEM,2,7)),
    tile_variant('levels',items=arr(ITEM,2,6)),
]


def validate(tile):
    if tile['type'] != 'table':
        return
    cells = set()
    for cell in tile.get('cell_icons', []):
        key = (cell['row'], cell['column'])
        if key in cells or key[0] >= len(tile['rows']) or key[1] >= len(tile['headers']):
            raise ValidationError(f"{tile['id']}: invalid or duplicate icon cell")
        cells.add(key)
        if 'labels' in cell:
            text = tile['rows'][key[0]][key[1]] if key[1] < len(tile['rows'][key[0]]) else ''
            if len(cell['labels']) != len(cell['icons']):
                raise ValidationError(f"{tile['id']}: icon labels must match icon count")
            spans = []
            for label in cell['labels']:
                start = text.find(label)
                if start < 0 or text.find(label, start + 1) >= 0:
                    raise ValidationError(f"{tile['id']}: icon label must occur exactly once in its cell")
                end = start + len(label)
                if any(start < b and a < end for a,b in spans):
                    raise ValidationError(f"{tile['id']}: overlapping icon labels")
                spans.append((start,end))
    if any(len(row) != len(tile['headers']) for row in tile['rows']):
        raise ValidationError(f"{tile['id']}: table row width mismatch")
