"""Strict UTF-8 JSON decoding for all untrusted document inputs."""
import json


def reject_duplicates(pairs):
    d={}
    for k,v in pairs:
        if k in d: raise ValueError('Duplicate JSON key.')
        d[k]=v
    return d


def reject_constant(value): raise ValueError('Non-finite number.')


def decode(raw: bytes):
    return json.loads(raw.decode('utf-8'), object_pairs_hook=reject_duplicates,
                      parse_constant=reject_constant)
