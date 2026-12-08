"""Local SQLite read benchmark; synthetic catalog, warm OS cache, fresh connection per read."""
import argparse
import json
from pathlib import Path
import sqlite3
import statistics
import sys
import tempfile
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'visual')]
from neon_explain import catalog, product


def populate(connection, documents, localized):
    source = json.loads((ROOT / 'catalog/devops.json').read_text())
    translation = json.loads((ROOT / 'catalog/devops.ru.json').read_text())
    if not localized:
        source['tiles'] = source['tiles'][:3]
    families = documents // 2 if localized else documents
    sizes = []
    audit = lambda *args: None
    for i in range(families):
        ident = f'bench-{i:06d}'
        source.update(id=ident, title=f'Engineering reliability reference {i:06d}',
                      subtitle=f'Unique marker benchmark-signal-{i:06d}')
        catalog.save(connection, source, None, audit)
        sizes.append(len(catalog.encode(source).encode()))
        if localized:
            translation.update(id=ident + '--l10n--ru',
                               title=f'Инженерная надёжность {i:06d}',
                               subtitle=f'Локальный маркер ru-signal-{i:06d}',
                               translation={'source_id': ident, 'source_digest': catalog.digest(source)})
            catalog.save(connection, translation, None, audit)
            sizes.append(len(catalog.encode(translation).encode()))
    catalog.show(connection, source['id'], 1, audit)
    return families, sizes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--documents', type=int, default=10000,
                        help='Total stored documents, including translations.')
    parser.add_argument('--samples', type=int, default=100)
    parser.add_argument('--localized', action='store_true',
                        help='Use full DevOps EN/RU sheets; two documents per family.')
    args = parser.parse_args()
    if args.documents < 1 or args.samples < 10 or (args.localized and args.documents % 2):
        parser.error('Use positive documents (even for --localized) and at least ten samples.')
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'benchmark.sqlite3'
        start = perf_counter()
        with sqlite3.connect(path) as c:
            c.executescript(product.DOMAIN_SCHEMA)
            c.execute('PRAGMA journal_mode=WAL')
            families, sizes = populate(c, args.documents, args.localized)
        c.close()
        print(f'SQLite {sqlite3.sqlite_version}; {args.documents} documents; {families} families; '
              f'mean JSON {statistics.mean(sizes):.0f} B; DB {path.stat().st_size/1024/1024:.1f} MiB; '
              f'populate {perf_counter()-start:.2f} s', flush=True)
        workloads = {
            'get latest': lambda c, i: catalog.get(c, f'bench-{i:06d}'),
            'describe': lambda c, i: catalog.describe(c, f'bench-{i:06d}'),
            'selective text search': lambda c, i: catalog.search(c, f'benchmark-signal-{i:06d}'),
            'broad text search': lambda c, i: catalog.search(c, 'reliability'),
            'grouped selective': lambda c, i: catalog.search(c, f'benchmark-signal-{i:06d}', grouped=True),
            'grouped broad': lambda c, i: catalog.search(c, 'reliability', grouped=True),
            'grouped short term': lambda c, i: catalog.search(c, 'ci', grouped=True),
            'catalog page': lambda c, i: catalog.search(c, limit=100, offset=i//100*100),
            'grouped catalog page': lambda c, i: catalog.search(c, limit=100, offset=i//100*100, grouped=True),
            'active marker': lambda c, i: catalog.display(c),
            'active document': lambda c, i: catalog.active(c),
        }
        if args.localized:
            workloads['grouped translation match'] = lambda c, i: catalog.search(c, f'ru-signal-{i:06d}', grouped=True)
        for name, func in workloads.items():
            samples = []
            for n in range(args.samples + 5):
                i = n * 7919 % families
                start = perf_counter()
                c = sqlite3.connect(path)
                try:
                    c.execute('BEGIN')
                    result = func(c, i)
                    if name in ('selective text search', 'grouped selective', 'grouped translation match'):
                        assert result[0]['id'] == f'bench-{i:06d}'
                    if name == 'grouped translation match':
                        assert result[0]['languages'] == ['en', 'ru']
                finally:
                    c.close()
                if n >= 5:
                    samples.append((perf_counter() - start) * 1000)
            p95 = statistics.quantiles(samples, n=100, method='inclusive')[94]
            print(f'{name:27s} p50={statistics.median(samples):8.3f} ms  p95={p95:8.3f} ms', flush=True)


if __name__ == '__main__':
    main()
