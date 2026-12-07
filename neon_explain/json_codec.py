"""Strict, bounded UTF-8 JSON decoding for untrusted inputs."""
import json
import math

MAX_DEPTH = 32
MAX_NODES = 100_000
MIN_INTEGER = -(2**63)
MAX_INTEGER = 2**63 - 1


def reject_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON key.')
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError('Non-finite number.')


def finite_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError('Non-finite number.')
    return number


def bounded_int(value):
    if len(value) > 20:
        raise ValueError('Integer out of range.')
    number = int(value)
    if not MIN_INTEGER <= number <= MAX_INTEGER:
        raise ValueError('Integer out of range.')
    return number


def check_unicode(value):
    if any(0xD800 <= ord(char) <= 0xDFFF for char in value):
        raise ValueError('Invalid Unicode scalar.')


def decode(raw: bytes):
    try:
        result = json.loads(raw.decode('utf-8'), object_pairs_hook=reject_duplicates,
                            parse_constant=reject_constant, parse_float=finite_float,
                            parse_int=bounded_int)
    except RecursionError as exc:
        raise ValueError('JSON nesting limit exceeded.') from exc
    pending = [(result, 0)]
    count = 0
    while pending:
        value, depth = pending.pop()
        count += 1
        if depth > MAX_DEPTH or count > MAX_NODES:
            raise ValueError('JSON structure limit exceeded.')
        if isinstance(value, dict):
            for key in value:
                check_unicode(key)
            pending.extend((item, depth + 1) for item in value.values())
        elif isinstance(value, list):
            pending.extend((item, depth + 1) for item in value)
        elif isinstance(value, str):
            check_unicode(value)
    return result
