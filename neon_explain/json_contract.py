"""Closed JSON Schema subset used by declarative contracts."""
import math
import re


def obj(properties, required=None):
    return {'type':'object', 'properties':properties, 'required':list(properties) if required is None else required, 'additionalProperties':False}


def arr(items, minimum=1, maximum=24):
    return {'type':'array','items':items,'minItems':minimum,'maxItems':maximum}


def string(maximum=300, minimum=1):
    return {'type':'string','minLength':minimum,'maxLength':maximum}


def integer(minimum, maximum):
    return {'type':'integer','minimum':minimum,'maximum':maximum}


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
        if 'enum' in spec and value not in spec['enum']: fail('unsupported value')
        if not spec.get('minLength',0)<=len(value)<=spec.get('maxLength',10000): fail('invalid length')
        if any(ord(c)<32 or 127<=ord(c)<160 or 0xD800<=ord(c)<=0xDFFF for c in value): fail('control or invalid Unicode character')
        if 'pattern' in spec and not re.fullmatch(spec['pattern'],value): fail('invalid identifier')
    elif kind=='integer':
        if type(value) is not int or not spec['minimum']<=value<=spec['maximum']: fail('integer out of range')
    elif kind=='number':
        if type(value) not in (int,float) or not spec['minimum']<=value<=spec['maximum'] or not math.isfinite(value): fail('finite number out of range')
    else: fail('unsupported schema rule')
