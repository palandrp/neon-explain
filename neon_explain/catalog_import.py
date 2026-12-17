"""Atomic bundle import policies; caller owns the local transaction."""
import re
from . import catalog
from .schema import ValidationError, validate


def import_document(c, document, audit, show=False, *, owner_id=None):
    validate(document)
    try: existing=catalog.get(c,document['id'])
    except catalog.NotFound: existing=None
    if existing:
        if existing['archived'] or existing['document']!=document:
            raise catalog.Conflict('ID already exists with different content or is archived; use revision-aware tools.')
        record=existing
    else:
        record=catalog.save(c,document,None,audit,allow_stale=True,owner_id=owner_id)
    if show: catalog.show(c,document['id'],record['revision'],audit)
    return catalog.metadata(record)



def import_localized_bundle(c, documents, audit, show=False, *, expected_digests=None, owner_id=None):
    """Import sources and translations atomically; promote only matching legacy content."""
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
            catalog.save(c,d,old['revision'] if old else None,audit,owner_id=owner_id)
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
            catalog.save(c,d,old['revision'],audit,owner_id=owner_id)
        else: import_document(c,d,audit,owner_id=owner_id)
    for d in variants:
        source=catalog.get(c,d['translation']['source_id'])
        if d['translation']['source_digest']!=catalog.digest(source['document']):
            raise catalog.Conflict('Translation does not match the source in bundle: '+d['id'])
        import_document(c,d,audit,owner_id=owner_id)
    if show:
        first=sources[0] if sources else documents[0]
        catalog.show(c,first['id'],catalog.get(c,first['id'])['revision'],audit)
    return len(documents)
