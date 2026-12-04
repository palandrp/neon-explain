"""Import validated portable documents from stdin; no runtime filesystem catalog."""
import argparse
import json
import sys
from . import catalog
from .schema import MAX_BYTES, ValidationError
from .mcp_server import reject_duplicates, reject_constant

MAX_LINE=MAX_BYTES*6+1024  # Escaped Unicode may occupy six bytes per character.


def import_document(c, document, audit, show=False):
    from .schema import validate
    validate(document)
    try: existing=catalog.get(c,document['id'])
    except catalog.NotFound: existing=None
    if existing:
        if existing['archived'] or existing['document']!=document:
            raise catalog.Conflict('ID already exists with different content or is archived; use revision-aware tools.')
        record=existing
    else:
        record=catalog.save(c,document,None,audit)
    if show: catalog.show(c,document['id'],record['revision'],audit)
    return catalog.metadata(record)


def main():
    from neon_core import db
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ndjson',action='store_true',help='Read one document per line.')
    parser.add_argument('--show',action='store_true',help='Select the first imported document.')
    args=parser.parse_args()
    def decode(raw):
        if len(raw)>MAX_LINE: raise ValidationError('Import document too large.')
        return json.loads(raw.decode('utf-8'),object_pairs_hook=reject_duplicates,parse_constant=reject_constant)
    try:
        if args.ndjson:
            def documents():
                while raw:=sys.stdin.buffer.readline(MAX_LINE+1):
                    if raw.strip(): yield decode(raw)
        else:
            def documents(): yield decode(sys.stdin.buffer.read(MAX_LINE+1))
        with db.transaction(write=True) as c:
            db.check_schema(c)
            count=0
            for document in documents():
                import_document(c,document,lambda *a:db.audit(c,'cli:catalog',*a),args.show and count==0)
                count+=1
        print(f'Imported or matched {count} documents.')
    except (ValueError,UnicodeError,RecursionError) as exc:
        raise SystemExit(f'Import rejected: {exc}') from None


if __name__=='__main__':main()
