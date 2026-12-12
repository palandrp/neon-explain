"""Shared structural equivalence for portable bundles and agent writes."""
from .schema import SCHEMA


def visual_signature(document):
    """Compare visual structure while allowing localized text and node line wrapping."""
    variants = {item['properties']['type']['const']: item
                for item in SCHEMA['properties']['tiles']['items']['oneOf']}

    def signature(value, spec, field=None):
        if spec.get('type') == 'object':
            return {key: signature(item, spec['properties'][key], key)
                    for key, item in value.items()}
        if spec.get('type') == 'array':
            if field == 'lines':
                return None
            return [signature(item, spec['items'], field) for item in value]
        if (spec.get('type') == 'string' and not {'enum', 'pattern', 'const'} & spec.keys()
                and field not in ('unit', 'expression', 'symbol')):
            return None
        return value

    return [signature(tile, variants[tile['type']]) for tile in document['tiles']]
