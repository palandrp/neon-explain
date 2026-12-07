"""Merge icons from a reviewed local Lucide source checkout; never fetch at runtime."""
import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory
from .build import compile_bundle, sanitize, TARGET
from .local import MANIFEST, BRAND_PACK, valid_id


def merge(source, release, existing, *, on_unsupported=None):
    if not re.fullmatch(r'\d+\.\d+\.\d+', release):
        raise ValueError('Expected a tagged Lucide release.')
    records = {item['id']: item for item in existing}
    source = Path(source)
    if not (source/'LICENSE').is_file():
        raise ValueError('Expected Lucide source checkout with license.')
    paths = sorted((source/'icons').glob('*.svg'))
    if not paths:
        raise ValueError('No icons found.')
    for path in paths:
        ident = 'lucide:'+path.stem
        # Retain existing glyphs and semantic aliases for historical documents.
        if ident in records:
            continue
        try:
            metadata = path.with_suffix('.json')
            if path.is_symlink() or metadata.is_symlink() or not path.is_file() or not metadata.is_file():
                raise ValueError('Expected regular icon files.')
            if path.stat().st_size > 65536 or metadata.stat().st_size > 65536:
                raise ValueError('Icon source exceeds size limit.')
            meta = json.loads(metadata.read_text(encoding='utf-8'))
            raw = path.read_text(encoding='utf-8')
            if '<!' in raw or '<?' in raw:
                raise ValueError('Unsupported SVG document.')
            root = ET.fromstring(raw)
            if root.tag != '{http://www.w3.org/2000/svg}svg' or root.attrib.get('viewBox') != '0 0 24 24':
                raise ValueError('Unsupported Lucide viewBox.')
            for child in root:
                child.tag = child.tag.removeprefix('{http://www.w3.org/2000/svg}')
            body = sanitize(''.join(ET.tostring(child, encoding='unicode') for child in root))
            if not isinstance(meta, dict):
                raise ValueError('Expected icon metadata object.')
            categories = meta.get('categories') or ['general']
            tags = meta.get('tags', [])
            if not valid_id(ident) or any(not isinstance(values, list) or
                                          any(not isinstance(value, str) or not value for value in values)
                                          for values in (categories, tags)):
                raise ValueError('Unsupported icon metadata.')
            records[ident] = dict(id=ident,name=path.stem.replace('-',' ').title(),
                                  category=categories[0],tags=sorted(set(tags+categories)),
                                  collection='lucide',release=release,
                                  source=f'https://github.com/lucide-icons/lucide/blob/{release}/icons/{path.name}',body=body)
        except (ValueError, ET.ParseError, OSError) as exc:
            if on_unsupported is None:
                raise
            on_unsupported(ident, str(exc))
    return sorted(records.values(),key=lambda item:item['id'])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('--release',required=True)
    parser.add_argument('--skip-unsupported', action='store_true',
                        help='Report and omit unsupported new glyphs; retain existing assets.')
    args=parser.parse_args()
    # The caller verifies the source checkout and its license before importing.
    existing=json.loads(MANIFEST.read_text(encoding='utf-8'))
    skipped=[]
    def report(ident, reason):
        skipped.append(ident)
        print(f'Skipped {ident}: {reason}', file=sys.stderr)
    data=merge(args.source,args.release,existing,
               on_unsupported=report if args.skip_unsupported else None)
    with TemporaryDirectory() as folder:
        candidate=Path(folder)/'manifest.json'
        candidate.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        bundle=compile_bundle(candidate, extra_paths=(BRAND_PACK,))
        MANIFEST.write_text(candidate.read_text(encoding='utf-8'),encoding='utf-8')
        TARGET.write_text(bundle,encoding='utf-8')
    print(f'{len(data)} assets ({len(data)-len(existing)} added, {len(skipped)} skipped)')


if __name__=='__main__':
    main()
