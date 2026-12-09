"""Export the Explain authoring contract and validate portable document bundles."""
import argparse
import json
import re
from pathlib import Path

from neon_visual import version_info
from . import __version__
from .catalog import digest
from .json_codec import decode
from .schema import MAX_BYTES, SCHEMA, validate

ROOT = Path(__file__).resolve().parents[1]
MAX_FILE_BYTES = 1024 * 1024


def exports():
    pin = (ROOT / 'VISUAL_COMMIT').read_text(encoding='ascii').strip()
    if not re.fullmatch(r'[0-9a-f]{40}', pin):
        raise ValueError('Invalid Visual commit pin.')
    base = f'https://github.com/palandrp/neon-visual/blob/{pin}/'
    paths = {
        'agent_instructions': 'AGENTS.md',
        'authoring_guide': 'docs/authoring.md',
        'tile_schema': 'contracts/visual.schema.json',
        'capabilities': 'contracts/capabilities.json',
        'asset_index': 'contracts/asset-index.json',
        'examples': 'examples/',
    }
    links = {key: {'path': 'visual/' + path,
                   'url': (base.replace('/blob/', '/tree/') if path.endswith('/') else base) + path}
             for key, path in paths.items()}
    visual = version_info()
    return {
        'document.schema.json': SCHEMA,
        'authoring.json': {
            'contract_version': 1,
            'explain_version': __version__,
            'document_schema_version': 1,
            'document_schema': 'contracts/document.schema.json',
            'instructions': 'AGENTS.md',
            'max_document_bytes': MAX_BYTES,
            'visual': {'version': visual['visual_version'], 'api': visual['visual_api'],
                       'commit': pin, 'schema_version': visual['visual_schema_version'],
                       'repository': 'https://github.com/palandrp/neon-visual',
                       'resources': links},
            'validation': 'PYTHONPATH=visual:. python3 -m neon_explain.authoring --validate FILE...',
        },
    }


def publish(*, check=False):
    output = ROOT / 'contracts'
    if not check:
        output.mkdir(exist_ok=True)
    for name, value in exports().items():
        path = output / name
        content = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n'
        if check:
            if not path.is_file() or path.read_text(encoding='utf-8') != content:
                raise ValueError(f'Out of date: {path.relative_to(ROOT)}; run make authoring-contracts.')
        else:
            path.write_text(content, encoding='utf-8')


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


def validate_bundle(paths):
    documents = {}
    for path in paths:
        try:
            with path.open('rb') as stream:
                raw = stream.read(MAX_FILE_BYTES + 1)
            if len(raw) > MAX_FILE_BYTES:
                raise ValueError('Input exceeds 1 MiB.')
            document = validate(decode(raw))
            if document['id'] in documents:
                raise ValueError('Duplicate document ID in bundle.')
            documents[document['id']] = document
        except (OSError, ValueError, RecursionError) as exc:
            raise ValueError(f'{path}: {exc}') from exc
    for ident, document in documents.items():
        link = document.get('translation')
        if not link:
            continue
        source = documents.get(link['source_id'])
        if source is None or source.get('translation'):
            raise ValueError(f'{ident}: include the canonical source in the validation bundle.')
        if link['source_digest'] != digest(source):
            raise ValueError(f'{ident}: source digest mismatch.')
        if visual_signature(document) != visual_signature(source):
            raise ValueError(f'{ident}: source and translation visual structures differ.')
    return len(documents)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--generate', action='store_true')
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--validate', nargs='+', type=Path, metavar='FILE')
    args = parser.parse_args()
    try:
        if args.validate:
            count = validate_bundle(args.validate)
            print(f'Authoring validation PASS: {count} document(s). Content fidelity, catalog state and rendering not checked.')
        else:
            publish(check=args.check)
            print('Authoring contracts ' + ('PASS' if args.check else 'generated'))
    except (OSError, ValueError, RecursionError) as exc:
        parser.exit(1, f'Authoring: {exc}\n')


if __name__ == '__main__':
    main()
