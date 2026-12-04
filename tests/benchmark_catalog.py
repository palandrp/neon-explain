"""Local SQLite read-path benchmark; synthetic catalog, warm OS cache, fresh connection per read."""
import argparse
import json
from pathlib import Path
import sqlite3
import statistics
import sys
import tempfile
from time import perf_counter

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from neon_explain import catalog, product


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--documents',type=int,default=10000)
    parser.add_argument('--samples',type=int,default=100)
    args=parser.parse_args()
    if args.documents<1 or args.samples<10: parser.error('Use positive documents and at least ten samples.')
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'benchmark.sqlite3'
        doc=json.loads((ROOT/'catalog/devops.json').read_text())
        doc['tiles']=doc['tiles'][:3]
        sizes=[]
        with sqlite3.connect(path) as c:
            c.executescript(product.DOMAIN_SCHEMA)
            c.execute('PRAGMA journal_mode=WAL')
            for i in range(args.documents):
                doc['id']=f'bench-{i:06d}'
                doc['title']=f'Engineering reliability reference {i:06d}'
                doc['subtitle']=f'Unique marker benchmark-signal-{i:06d}'
                sizes.append(len(catalog.encode(doc).encode()))
                catalog.save(c,doc,None,lambda *args:None)
            catalog.show(c,doc['id'],1,lambda *args:None)
        c.close()
        print(f'SQLite {sqlite3.sqlite_version}; {args.documents} documents; mean JSON size {statistics.mean(sizes):.0f} B; DB {path.stat().st_size/1024/1024:.1f} MiB')
        workloads={
            'get latest':lambda c,i:catalog.get(c,f'bench-{i:06d}'),
            'selective text search':lambda c,i:catalog.search(c,f'benchmark-signal-{i:06d}'),
            'broad text search':lambda c,i:catalog.search(c,'reliability'),
            'catalog page':lambda c,i:catalog.search(c,limit=100,offset=i//100*100),
            'active marker':lambda c,i:catalog.display(c),
        }
        for name,func in workloads.items():
            samples=[]
            for n in range(args.samples+5):
                i=n*7919%args.documents
                start=perf_counter()
                c=sqlite3.connect(path)
                try:
                    c.execute('BEGIN'); result=func(c,i)
                    if name=='selective text search': assert result[0]['id']==f'bench-{i:06d}'
                finally: c.close()
                if n>=5: samples.append((perf_counter()-start)*1000)
            print(f'{name:24s} p50={statistics.median(samples):8.3f} ms  p95={statistics.quantiles(samples,n=100,method="inclusive")[94]:8.3f} ms')


if __name__=='__main__':main()
