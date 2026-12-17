"""Import validated portable documents from stdin; no runtime filesystem catalog."""
import argparse
import sys
from .catalog_import import import_document, import_localized_bundle
from .ownership import account_by_email
from .schema import MAX_BYTES, ValidationError
from .json_codec import decode as decode_json

MAX_LINE=MAX_BYTES*6+1024  # Escaped Unicode may occupy six bytes per character.


def main():
    from neon_core import db
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ndjson',action='store_true',help='Read one document per line.')
    parser.add_argument('--localizations',action='store_true',help='Import a related bundle and promote matching non-English sources.')
    parser.add_argument('--upgrade',action='store_true',help='Read an expected-digest map before the localized NDJSON bundle.')
    parser.add_argument('--owner',help='Enabled account email for new explanation families.')
    parser.add_argument('--show',action='store_true',help='Select the first imported document.')
    args=parser.parse_args()
    if args.upgrade and not args.localizations: parser.error('--upgrade requires --localizations')
    def decode(raw):
        if len(raw)>MAX_LINE: raise ValidationError('Import document too large.')
        return decode_json(raw)
    try:
        if args.ndjson or args.localizations:
            def documents():
                while raw:=sys.stdin.buffer.readline(MAX_LINE+1):
                    if raw.strip(): yield decode(raw)
        else:
            def documents(): yield decode(sys.stdin.buffer.read(MAX_LINE+1))
        with db.transaction(write=True) as c:
            db.check_schema(c)
            audit=lambda *a:db.audit(c,'cli:catalog',*a)
            owner=account_by_email(c,args.owner) if args.owner else None
            if args.localizations:
                stream=iter(documents())
                expected=next(stream,None) if args.upgrade else None
                if args.upgrade and not isinstance(expected,dict): raise ValidationError('Expected digest map required.')
                count=import_localized_bundle(c,stream,audit,args.show,expected_digests=expected,owner_id=owner)
            else:
                count=0
                for document in documents():
                    import_document(c,document,audit,args.show and count==0,owner_id=owner)
                    count+=1
        print(f'Imported or matched {count} documents.')
    except (ValueError,UnicodeError,RecursionError) as exc:
        raise SystemExit(f'Import rejected: {exc}') from None


if __name__=='__main__':main()
