"""Read-only in-process registry; no application, database or transport imports."""
import copy
import json
import re
from pathlib import Path
from .contract import ID_PATTERN, MAX_ID_LENGTH, MAX_PAGE, RegistryError

MANIFEST = Path(__file__).with_name('manifest.json')
BRAND_PACK = Path(__file__).with_name('brand-pack.json')


def load_records(path=MANIFEST, *, extra_paths=None):
    # Explicit alternate manifests are standalone unless their caller supplies packs.
    paths = (BRAND_PACK,) if extra_paths is None and Path(path).resolve() == MANIFEST.resolve() else (extra_paths or ())
    records = []
    for source in (path, *paths):
        rows = json.loads(Path(source).read_text(encoding='utf-8'))
        if not isinstance(rows, list):
            raise ValueError('Expected an asset manifest array.')
        records.extend(rows)
    return records


def valid_id(value):
    return isinstance(value, str) and len(value) <= MAX_ID_LENGTH and re.fullmatch(ID_PATTERN, value) is not None


class LocalRegistry:
    def __init__(self, path=MANIFEST, *, extra_paths=None):
        records = load_records(path, extra_paths=extra_paths)
        self._records = {}
        self._index = []
        for row in records:
            if (not isinstance(row,dict) or any(not isinstance(row.get(k),str) or not row[k] for k in ('id','name','category','collection','release','source','body'))
                    or not isinstance(row.get('tags'),list) or any(not isinstance(t,str) or not t for t in row['tags'])):
                raise ValueError('Invalid visual asset metadata.')
            key = row['id']
            if not valid_id(key) or key in self._records:
                raise ValueError('Invalid or duplicate asset ID in manifest.')
            meta = {k: row[k] for k in ('id','name','category','tags','collection','release','source','color','monochrome_color') if k in row}
            self._records[key] = meta
            title = ' '.join((key, meta['name'])).casefold()
            text = ' '.join((title, meta['category'], *meta['tags'])).casefold()
            self._index.append((key, meta['category'], title, text))

    def contains(self, asset_id):
        return valid_id(asset_id) and asset_id in self._records

    def get(self, asset_id):
        if not self.contains(asset_id):
            raise RegistryError('Unknown visual asset.')
        return copy.deepcopy(self._records[asset_id])

    def search(self, query='', *, category='', limit=30, offset=0):
        if (not isinstance(query, str) or len(query) > 200 or
                not isinstance(category, str) or len(category) > 64 or
                type(limit) is not int or not 1 <= limit <= MAX_PAGE or
                type(offset) is not int or not 0 <= offset <= 2**31-1):
            raise RegistryError('Invalid asset search parameters.')
        q = query.casefold().strip()
        terms = re.findall(r'[^\W_]+', q)
        if q and not terms:
            return {'items': [], 'total': 0, 'offset': offset, 'limit': limit}
        ranked = []
        for key, cat, title, text in self._index:
            if category and cat != category.casefold():
                continue
            if not all(term in text for term in terms):
                continue
            score = (1000 if q == key else 0) + (100 if q and q in title else 0) + sum(10 for t in terms if t in title)
            ranked.append((-score, key))
        ranked.sort()
        return {'items': [self.get(key) for _, key in ranked[offset:offset+limit]],
                'total': len(ranked), 'offset': offset, 'limit': limit}
