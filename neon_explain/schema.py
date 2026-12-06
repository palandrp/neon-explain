"""Document envelope and validation composition; tile semantics belong to providers."""
import json
from .json_contract import obj, arr, string, integer, check, ValidationError
from .tile_contract import BASE, SLUG, TONE, ASSET_ID
from .visual_assets import registry
from .visual_composition import TILES

MAX_BYTES = 96 * 1024

DOC_ID = {**string(96), 'pattern':r'^[a-z0-9]+(?:-[a-z0-9]+)*(?:--l10n--[a-z0-9]+(?:-[a-z0-9]+)*)?$'}
LANGUAGE = {**string(20),'pattern':r'^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$'}
TRANSLATION = obj({'source_id':SLUG,'source_digest':{**string(64,64),'pattern':r'^[0-9a-f]{64}$'}})
LOCALE_SEPARATOR = '--l10n--'
VARIANTS = TILES.variants
TILE = {'oneOf':VARIANTS}
SCHEMA = {'$schema':'https://json-schema.org/draft/2020-12/schema', **obj({
    'schema_version':{'const':1},'id':DOC_ID,'title':string(120),'subtitle':string(280,0),
    'language':LANGUAGE,
    'tags':arr(string(48),0,16),'sources':arr(string(300),0,10),'tiles':arr(TILE,1,24),
    'translation':TRANSLATION
}, ['schema_version','id','title','subtitle','language','tags','sources','tiles'])}


def validate(document, *, assets=None):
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
    provider = assets
    checked_assets = set()
    for tile in document['tiles']:
        if tile['id'] in ids: raise ValidationError(f"duplicate tile id: {tile['id']}")
        ids.add(tile['id'])
        TILES.validate(tile)
        for ref in TILES.asset_references(tile):
            if ref in checked_assets: continue
            if provider is None: provider = registry()
            if not provider.contains(ref): raise ValidationError(f'Unknown visual asset: {ref}')
            checked_assets.add(ref)
    return document
