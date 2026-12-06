"""Small, closed JSON Schema subset. The schema is both the agent contract and validator input."""
import json
import re
from .visual_assets import registry, ID_PATTERN, MAX_ID_LENGTH

MAX_BYTES = 96 * 1024


def obj(properties, required=None):
    return {'type':'object', 'properties':properties, 'required':list(properties) if required is None else required, 'additionalProperties':False}


def arr(items, minimum=1, maximum=24):
    return {'type':'array','items':items,'minItems':minimum,'maxItems':maximum}


def string(maximum=300, minimum=1):
    return {'type':'string','minLength':minimum,'maxLength':maximum}


def integer(minimum, maximum):
    return {'type':'integer','minimum':minimum,'maximum':maximum}


SLUG = {**string(64), 'pattern':r'^[a-z0-9]+(?:-[a-z0-9]+)*$'}
DOC_ID = {**string(96), 'pattern':r'^[a-z0-9]+(?:-[a-z0-9]+)*(?:--l10n--[a-z0-9]+(?:-[a-z0-9]+)*)?$'}
LANGUAGE = {**string(20),'pattern':r'^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$'}
TRANSLATION = obj({'source_id':SLUG,'source_digest':{**string(64,64),'pattern':r'^[0-9a-f]{64}$'}})
LOCALE_SEPARATOR = '--l10n--'
TONE = {'type':'string','enum':['cyan','pink','blue','amber','neutral','green','red']}
ASSET_ID = {**string(MAX_ID_LENGTH), 'pattern': ID_PATTERN}
ITEM = obj({'label':string(80), 'body':string(360,0), 'tone':TONE, 'icon':ASSET_ID}, ['label','body','tone'])
NODE = obj({'id':SLUG,'lines':arr(string(30),1,3),'x':integer(0,590),'y':integer(0,210),'w':integer(55,300),'h':integer(28,110),'tone':TONE,'icon':ASSET_ID}, ['id','lines','x','y','w','h','tone'])
EDGE = obj({'from':SLUG,'to':SLUG})
BASE = {'id':SLUG,'title':string(100),'span':integer(2,12),'tone':TONE,'icon':ASSET_ID}
CELL_ICONS = obj({'row':integer(0,9),'column':integer(0,3),'icons':arr(ASSET_ID,1,6)})

def tile_variant(kind, **fields):
    props={**BASE,'type':{'const':kind},**fields}
    return obj(props,[key for key in props if key not in ('icon','cell_icons')])
VARIANTS = [
    tile_variant('list',items=arr(ITEM,1,10)),
    tile_variant('table',headers=arr(string(60),2,4),rows=arr(arr(string(240,0),2,4),1,10),cell_icons=arr(CELL_ICONS,0,40)),
    tile_variant('flow',items=arr(ITEM,2,7)),
    tile_variant('graph',nodes=arr(NODE,2,14),edges=arr(EDGE,1,24),caption=string(300,0)),
    tile_variant('levels',items=arr(ITEM,2,6)),
]
TILE = {'oneOf':VARIANTS}
SCHEMA = {'$schema':'https://json-schema.org/draft/2020-12/schema', **obj({
    'schema_version':{'const':1},'id':DOC_ID,'title':string(120),'subtitle':string(280,0),
    'language':LANGUAGE,
    'tags':arr(string(48),0,16),'sources':arr(string(300),0,10),'tiles':arr(TILE,1,24),
    'translation':TRANSLATION
}, ['schema_version','id','title','subtitle','language','tags','sources','tiles'])}


class ValidationError(ValueError):
    pass


def check(value, spec, path='$'):
    def fail(reason):
        raise ValidationError(f'{path}: {reason}')
    if 'oneOf' in spec:
        candidates = [s for s in spec['oneOf'] if isinstance(value,dict) and value.get('type') == s['properties']['type']['const']]
        if len(candidates)!=1: fail('unknown tile type')
        check(value,candidates[0],path); return
    if 'const' in spec:
        if type(value) is not type(spec['const']) or value != spec['const']: fail(f"expected {spec['const']!r}")
        return
    kind=spec['type']
    if kind=='object':
        if not isinstance(value,dict): fail('expected object')
        missing=set(spec['required'])-value.keys(); extra=value.keys()-spec['properties'].keys()
        if missing or extra: fail(f'missing fields {sorted(missing)}; unknown fields {sorted(extra)}')
        for key, val in value.items(): check(val,spec['properties'][key],f'{path}.{key}')
    elif kind=='array':
        if not isinstance(value,list) or not spec['minItems']<=len(value)<=spec['maxItems']: fail(f"expected array of {spec['minItems']}–{spec['maxItems']} items")
        for i,val in enumerate(value): check(val,spec['items'],f'{path}[{i}]')
    elif kind=='string':
        if not isinstance(value,str): fail('expected string')
        if 'enum' in spec and value not in spec['enum']: fail('unsupported tone')
        if not spec.get('minLength',0)<=len(value)<=spec.get('maxLength',10000): fail('invalid length')
        if any(ord(c)<32 or 127<=ord(c)<160 or 0xD800<=ord(c)<=0xDFFF for c in value): fail('control or invalid Unicode character')
        if 'pattern' in spec and not re.fullmatch(spec['pattern'],value): fail('invalid identifier')
    elif kind=='integer':
        if type(value) is not int or not spec['minimum']<=value<=spec['maximum']: fail('integer out of range')
    else: fail('unsupported schema rule')


def validate(document):
    check(document,SCHEMA)
    ident=document['id']; link=document.get('translation')
    if link:
        source=link['source_id']
        if LOCALE_SEPARATOR in source or ident!=source+LOCALE_SEPARATOR+document['language'].lower():
            raise ValidationError('Translation ID must be <source-id>--l10n--<lowercase-language>.')
    elif LOCALE_SEPARATOR in ident or len(ident)>64:
        raise ValidationError('Source ID must be at most 64 characters and omit --l10n--.')
    if len(json.dumps(document,ensure_ascii=False,separators=(',',':')).encode('utf-8'))>MAX_BYTES: raise ValidationError('document exceeds 96 KiB')
    ids=set()
    def asset(ref):
        if not registry().contains(ref): raise ValidationError(f'Unknown visual asset: {ref}')
    for tile in document['tiles']:
        if tile['id'] in ids: raise ValidationError(f"duplicate tile id: {tile['id']}")
        ids.add(tile['id'])
        for part in [tile,*tile.get('items',[]),*tile.get('nodes',[])]:
            if 'icon' in part: asset(part['icon'])
        cells=set()
        for cell in tile.get('cell_icons',[]):
            key=(cell['row'],cell['column'])
            if key in cells or key[0]>=len(tile['rows']) or key[1]>=len(tile['headers']):
                raise ValidationError(f"{tile['id']}: invalid or duplicate icon cell")
            cells.add(key)
            for ref in cell['icons']: asset(ref)
        if tile['type']=='table' and any(len(row)!=len(tile['headers']) for row in tile['rows']): raise ValidationError(f"{tile['id']}: table row width mismatch")
        if tile['type']=='graph':
            nodes={n['id']:n for n in tile['nodes']}
            if len(nodes)!=len(tile['nodes']): raise ValidationError(f"{tile['id']}: duplicate graph node")
            for i,n in enumerate(tile['nodes']):
                if n['x']+n['w']>600 or n['y']+n['h']>220: raise ValidationError(f"{tile['id']}: node outside graph bounds")
                if len(n['lines'])*13+8>n['h'] or any(len(line)*6.8+(32 if 'icon' in n else 10)>n['w'] for line in n['lines']): raise ValidationError(f"{tile['id']}: node label may not fit")
                for other in tile['nodes'][:i]:
                    if n['x']<other['x']+other['w'] and other['x']<n['x']+n['w'] and n['y']<other['y']+other['h'] and other['y']<n['y']+n['h']: raise ValidationError(f"{tile['id']}: overlapping nodes")
            seen=set()
            for e in tile['edges']:
                pair=(e['from'],e['to'])
                if pair[0] not in nodes or pair[1] not in nodes or pair[0]==pair[1] or pair in seen: raise ValidationError(f"{tile['id']}: invalid or duplicate edge")
                seen.add(pair)
    return document
