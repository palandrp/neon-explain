"""Import validated portable documents from stdin; no runtime filesystem catalog."""
import argparse
import json
import re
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
        record=catalog.save(c,document,None,audit,allow_stale=True)
    if show: catalog.show(c,document['id'],record['revision'],audit)
    return catalog.metadata(record)



def import_localized_bundle(c, documents, audit, show=False, *, expected_digests=None):
    """Import sources and translations atomically; promote only matching legacy content."""
    from .schema import validate
    documents=list(documents)
    if not documents: raise ValidationError('Empty localization bundle.')
    by_id={}
    for d in documents:
        validate(d)
        if d['id'] in by_id: raise ValidationError('Duplicate document ID in bundle.')
        by_id[d['id']]=d
    if expected_digests is not None:
        if (not isinstance(expected_digests,dict) or set(expected_digests)!=set(by_id)
                or any(not isinstance(v,str) or not re.fullmatch(r'[0-9a-f]{64}',v) for v in expected_digests.values())):
            raise ValidationError('Expected digests must match the bundle IDs.')
        # Check every precondition before writing any source or translation.
        previous={}
        for ident,d in by_id.items():
            try: old=catalog.get(c,ident)
            except catalog.NotFound: old=None
            if old and (old['archived'] or (old['document']!=d and catalog.digest(old['document'])!=expected_digests[ident])):
                raise catalog.Conflict('Document differs from expected content or is archived: '+ident)
            previous[ident]=old
        for d in documents:
            link=d.get('translation')
            if link:
                source=by_id.get(link['source_id'])
                if source is None: source=catalog.get(c,link['source_id'])['document']
                if link['source_digest']!=catalog.digest(source):
                    raise catalog.Conflict('Translation does not match the source: '+d['id'])
        for d in sorted(documents,key=lambda d: bool(d.get('translation'))):
            old=previous[d['id']]
            catalog.save(c,d,old['revision'] if old else None,audit)
        if show:
            first=next((d for d in documents if not d.get('translation')),documents[0])
            catalog.show(c,first['id'],catalog.get(c,first['id'])['revision'],audit)
        return len(documents)
    sources=[d for d in documents if not d.get('translation')]
    variants=[d for d in documents if d.get('translation')]
    for d in sources:
        try: old=catalog.get(c,d['id'])
        except catalog.NotFound: old=None
        if old and old['document']!=d:
            if old['archived']: raise catalog.Conflict('Archived source: '+d['id'])
            # Only promote a source when a supplied translation matches its content.
            # Source attribution may differ between imported package releases.
            def content(doc):
                return {k:v for k,v in doc.items() if k not in ('id','translation','sources')}
            matches=[v for v in variants if v['translation']['source_id']==d['id'] and
                     v['language']==old['document']['language'] and content(v)==content(old['document'])]
            if d['language']!='en' or old['document']['language']=='en' or not matches:
                raise catalog.Conflict('Source has local edits or differs from bundle: '+d['id'])
            # Preserve the former source including original attribution in its history.
            catalog.save(c,d,old['revision'],audit)
        else: import_document(c,d,audit)
    for d in variants:
        source=catalog.get(c,d['translation']['source_id'])
        if d['translation']['source_digest']!=catalog.digest(source['document']):
            raise catalog.Conflict('Translation does not match the source in bundle: '+d['id'])
        import_document(c,d,audit)
    if show:
        first=sources[0] if sources else documents[0]
        catalog.show(c,first['id'],catalog.get(c,first['id'])['revision'],audit)
    return len(documents)

def main():
    from neon_core import db
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ndjson',action='store_true',help='Read one document per line.')
    parser.add_argument('--localizations',action='store_true',help='Import a related bundle and promote matching non-English sources.')
    parser.add_argument('--upgrade',action='store_true',help='Read an expected-digest map before the localized NDJSON bundle.')
    parser.add_argument('--show',action='store_true',help='Select the first imported document.')
    args=parser.parse_args()
    if args.upgrade and not args.localizations: parser.error('--upgrade requires --localizations')
    def decode(raw):
        if len(raw)>MAX_LINE: raise ValidationError('Import document too large.')
        return json.loads(raw.decode('utf-8'),object_pairs_hook=reject_duplicates,parse_constant=reject_constant)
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
            if args.localizations:
                stream=iter(documents())
                expected=next(stream,None) if args.upgrade else None
                if args.upgrade and not isinstance(expected,dict): raise ValidationError('Expected digest map required.')
                count=import_localized_bundle(c,stream,audit,args.show,expected_digests=expected)
            else:
                count=0
                for document in documents():
                    import_document(c,document,audit,args.show and count==0)
                    count+=1
        print(f'Imported or matched {count} documents.')
    except (ValueError,UnicodeError,RecursionError) as exc:
        raise SystemExit(f'Import rejected: {exc}') from None


if __name__=='__main__':main()
