"""Document storage, immutable revisions and indexed discovery."""
import json
import hashlib
from datetime import datetime, timezone
from .schema import DOC_ID, LOCALE_SEPARATOR, check, validate, ValidationError
from .localization import visual_signature

from .catalog_contract import CATALOG_LIMIT, Conflict, NotFound, SourceLanguageConflict


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def get(c, ident, revision=None):
    check(ident, DOC_ID, 'id')
    if revision is not None and (type(revision) is not int or revision < 1):
        raise ValidationError('Invalid revision.')
    row = c.execute('SELECT r.document,r.rev,r.archived FROM explanation_revisions r JOIN explanations e ON e.id=r.id WHERE r.id=? AND r.rev=coalesce(?,e.rev)', (ident, revision)).fetchone()
    if not row: raise NotFound('Explanation or revision not found.')
    return {'document': json.loads(row[0]), 'revision': row[1], 'archived': bool(row[2]), 'owner_id':owner(c,ident)}


def source_id(ident):
    return ident.split(LOCALE_SEPARATOR,1)[0]


def owner(c, ident):
    row=c.execute('SELECT owner_id FROM explanation_owners WHERE source_id=?',(source_id(ident),)).fetchone()
    return row[0] if row else None


def default_owner(c):
    row=c.execute("SELECT owner_id FROM explain_owner_default WHERE id='default'").fetchone()
    return row[0] if row else None


def digest(document):
    return hashlib.sha256(json.dumps(document,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def family_rows(c, ident):
    root=source_id(ident); prefix=root+LOCALE_SEPARATOR
    # B-tree range over the unique ID index; no catalog scan.
    return c.execute('SELECT id,language,rev,archived FROM explanations WHERE id=? OR (id>=? AND id<?) ORDER BY id',
                     (root,prefix,prefix[:-1]+'.')).fetchall()


def describe(c, ident, revision=None):
    record=get(c,ident,revision)
    root=source_id(ident)
    source=record if root==ident and revision is None else get(c,root)
    fingerprint=digest(source['document'])
    locales=[]
    for row in family_rows(c,ident):
        if row[3]: continue
        link=None if row[0]==root else c.execute(
            "SELECT json_extract(document,'$.translation.source_digest') FROM explanation_revisions WHERE id=? AND rev=?",(row[0],row[2])).fetchone()[0]
        locales.append({'id':row[0],'language':row[1],'revision':row[2],'stale':row[0]!=root and link!=fingerprint})
    return record | {'source_id':root,'source_digest':digest(record['document']) if ident==root else fingerprint,
                     'localizations':locales}

def metadata(record):
    d=record['document']
    return {k:d[k] for k in ('id','title','subtitle','language','tags')} | {'revision':record['revision'],'tile_count':len(d['tiles']),'archived':record['archived'],'source_id':source_id(d['id']),'owner_id':record.get('owner_id')}


def _text(value):
    if isinstance(value,str): yield value
    elif isinstance(value,list):
        for item in value: yield from _text(item)
    elif isinstance(value,dict):
        for item in value.values(): yield from _text(item)


def _page(limit, offset):
    if type(limit) is not int or not 1<=limit<=CATALOG_LIMIT or type(offset) is not int or not 0<=offset<=2**31-1:
        raise ValidationError('Invalid page limit or offset.')


def search(c, query='', limit=30, offset=0, include_archived=False, *, grouped=False, archived_only=False):
    _page(limit, offset)
    if type(include_archived) is not bool or type(archived_only) is not bool or (include_archived and archived_only):
        raise ValidationError('Invalid archive filter.')
    status_filter='e.archived=1' if archived_only else '1' if include_archived else 'e.archived=0'
    if not isinstance(query,str) or len(query)>200 or any(0xD800<=ord(ch)<=0xDFFF or ord(ch)<32 for ch in query):
        raise ValidationError('Invalid search query.')
    phrase=' '.join(query.casefold().split()); tokens=phrase.split()
    root_expr="CASE WHEN instr(e.id,'--l10n--')>0 THEN substr(e.id,1,instr(e.id,'--l10n--')-1) ELSE e.id END"
    cols=f'e.id,e.title,e.subtitle,e.language,e.tags,e.rev,e.tile_count,e.archived,(SELECT owner_id FROM explanation_owners WHERE source_id={root_expr})'
    if not tokens:
        filters=[status_filter]
        if grouped: filters.append("instr(e.id,'--l10n--')=0")
        rows=c.execute(f'SELECT {cols} FROM explanations e WHERE '+ ' AND '.join(filters)+' ORDER BY e.id LIMIT ? OFFSET ?', (limit,offset))
    else:
        # FTS5 trigram filters substrings of three or more Unicode characters.
        # Short terms use a bounded per-row text predicate, never parse JSON.
        long=[t for t in tokens if len(t)>=3]; short=[t for t in tokens if len(t)<3]
        filters=[status_filter]; params=[]
        if long:
            filters.append('explanation_fts MATCH ?')
            params.append(' AND '.join('"'+t.replace('"','""')+'"' for t in long))
        for t in short:
            filters.append('instr(f.body,?)>0'); params.append(t)
        rank='(1000*(e.id=?)+800*(e.title_fold=?)+100*(instr(e.title_fold,?)>0)+50*(instr(e.id,?)>0)'
        scores=[phrase]*4
        for t in tokens:
            rank+=' + CASE WHEN instr(e.title_fold,?)>0 THEN 20 WHEN instr(e.id,?)>0 THEN 12 WHEN instr(e.tags_fold,?)>0 THEN 8 WHEN instr(e.subtitle_fold,?)>0 THEN 4 ELSE 1 END'
            scores.extend([t]*4)
        rank+=')'
        matched='FROM explanation_fts f JOIN explanations e ON e.fts_id=f.rowid WHERE '+ ' AND '.join(filters)
        if grouped:
            root_filter=' WHERE e.archived=1' if archived_only else ''
            sql=f'WITH matches AS (SELECT {root_expr} AS source_id,{rank} AS score {matched}), ranked AS (SELECT source_id,max(score) AS score FROM matches GROUP BY source_id) SELECT {cols} FROM ranked JOIN explanations e ON e.id=ranked.source_id{root_filter} ORDER BY ranked.score DESC,e.id LIMIT ? OFFSET ?'
        else: sql=f'SELECT {cols}, {rank} AS score {matched} ORDER BY score DESC,e.id LIMIT ? OFFSET ?'
        rows=c.execute(sql,(*scores,*params,limit,offset))
    result=[{'id':r[0],'title':r[1],'subtitle':r[2],'language':r[3],'tags':json.loads(r[4]),'revision':r[5],'tile_count':r[6],'archived':bool(r[7]),'source_id':source_id(r[0]),'owner_id':r[8]} for r in rows]
    if grouped:
        for entry in result:
            entry['languages']=[r[1] for r in family_rows(c,entry['id']) if bool(r[3])==archived_only]
    return result


def display(c):
    row=c.execute("SELECT d.explanation_id,e.rev,d.rev FROM explain_display d LEFT JOIN explanations e ON e.id=d.explanation_id WHERE d.id='active'").fetchone()
    marker={'id':row[0],'revision':row[1],'display_revision':row[2]} if row else {'id':None,'revision':None,'display_revision':0}
    marker['localization_revision']=[[r[0],r[2],r[3]] for r in family_rows(c,marker['id'])] if marker['id'] else []
    return marker


def active(c):
    marker=display(c)
    return {'display':marker,'explanation':describe(c,marker['id']) if marker['id'] else None}


def _write(c, document, old, archived, audit, action, *, owner_id=None):
    ident=document['id']; revision=old['revision']+1 if old else 1
    timestamp=now(); encoded=encode(document)
    values=(ident,document['title'],document['subtitle'],document['language'],encode(document['tags']),revision,len(document['tiles']),int(archived),timestamp,document['title'].casefold(),document['subtitle'].casefold(),' '.join(document['tags']).casefold())
    c.execute('INSERT INTO explanations(id,title,subtitle,language,tags,rev,tile_count,archived,updated,title_fold,subtitle_fold,tags_fold) VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET title=excluded.title,subtitle=excluded.subtitle,language=excluded.language,tags=excluded.tags,rev=excluded.rev,tile_count=excluded.tile_count,archived=excluded.archived,updated=excluded.updated,title_fold=excluded.title_fold,subtitle_fold=excluded.subtitle_fold,tags_fold=excluded.tags_fold',values)
    c.execute('INSERT INTO explanation_revisions(id,rev,document,archived,created) VALUES(?,?,?,?,?)',(ident,revision,encoded,int(archived),timestamp))
    rowid=c.execute('SELECT fts_id FROM explanations WHERE id=?',(ident,)).fetchone()[0]
    c.execute('DELETE FROM explanation_fts WHERE rowid=?',(rowid,))
    c.execute('INSERT INTO explanation_fts(rowid,body) VALUES(?,?)',(rowid,' '.join(_text(document)).casefold()))
    if old is None and ident==source_id(ident):
        owner_id=owner_id or default_owner(c)
        if owner_id is not None:
            c.execute('INSERT INTO explanation_owners(source_id,owner_id) VALUES(?,?)',(ident,owner_id))
    new={'document':document,'revision':revision,'archived':archived,'owner_id':owner(c,ident)}
    audit('explanations',ident,action,metadata(old) if old else None,metadata(new))
    return new


def save(c, document, expected_revision, audit, *, allow_stale=False, agent=False, owner_id=None):
    validate(document)
    if expected_revision is not None and (type(expected_revision) is not int or expected_revision<1): raise ValidationError('Invalid expected revision.')
    try: old=get(c,document['id'])
    except NotFound: old=None
    if old is None:
        if expected_revision is not None: raise Conflict('New explanation requires expected_revision=null.')
    elif old['revision']!=expected_revision: raise Conflict('Revision changed. Read current explanation and retry.')
    elif old['archived']: raise Conflict('Restore archived explanation before editing.')
    unchanged = old is not None and old['document']==document
    if unchanged and not agent: return old
    link=document.get('translation')
    if link:
        source=get(c,link['source_id'])
        if source['archived'] or source['document'].get('translation'):
            raise Conflict('Translation requires an active source document.')
        if source['document']['language'].lower()==document['language'].lower():
            raise ValidationError('Translation language must differ from source.')
        if (agent or not allow_stale) and link['source_digest']!=digest(source['document']):
            raise Conflict('Source changed. Read its current document before translating.')
        if agent and not unchanged and visual_signature(document)!=visual_signature(source['document']):
            raise ValidationError('Translation visual structure differs from source. Preserve the source layout and nonlocalized values.')
    else:
        if agent and old is None and document['language']!='en':
            raise ValidationError('New canonical sources must use language en. Save a linked localization separately.')
        if old and old['document']['language'].lower()!=document['language'].lower():
            if agent:
                raise SourceLanguageConflict('Agent edits cannot change canonical source language. Use the operator import workflow for migration.')
            if any(r[0]!=document['id'] and not r[3] for r in family_rows(c,document['id'])):
                raise Conflict('Cannot change the source language while translations exist.')
    if unchanged: return old
    return _write(c,document,old,False,audit,'update' if old else 'create',owner_id=owner_id)


def promote_to_english(c, document, expected_revision, audit):
    """Called inside a single authenticated write transaction."""
    validate(document)
    ident = document['id']
    if document['language'] != 'en' or 'translation' in document:
        raise ValidationError('Supply the English source document under the original ID.')
    current = get(c, ident)
    original = current['document']
    if type(expected_revision) is not int or current['revision'] != expected_revision:
        raise Conflict('Revision changed. Read the current explanation.')
    if current['archived'] or 'translation' in original or original['language'] == 'en':
        raise Conflict('Promotion requires an active non-English source.')
    if len(family_rows(c, ident)) != 1:
        raise Conflict('Localizations already exist, including possible archived variants. Review the family before migration.')
    if original['sources'] != document['sources'] or visual_signature(original) != visual_signature(document):
        raise ValidationError('Preserve the original references and visual structure.')
    if dict(original, language='en') == document:
        raise ValidationError('Translate the content before changing its language.')
    localized = dict(original, id=ident + LOCALE_SEPARATOR + original['language'].lower(),
                     translation={'source_id': ident, 'source_digest': digest(document)})
    validate(localized)
    # Only this guarded operation may replace an agent-facing source language.
    source = save(c, document, expected_revision, audit)
    variant = save(c, localized, None, audit, agent=True)
    if display(c)['id'] == ident:
        _select(c, localized['id'], audit)
    return {'source': metadata(source), 'localization': metadata(variant)}


def replace_tile(c, ident, tile, expected_revision, audit, *, agent=False):
    old=get(c,ident)
    if type(expected_revision) is not int or expected_revision!=old['revision']: raise Conflict('Revision changed. Read current explanation and retry.')
    if not isinstance(tile,dict) or not isinstance(tile.get('id'),str): raise ValidationError('Tile id required.')
    document=json.loads(encode(old['document']))
    for i,current in enumerate(document['tiles']):
        if current['id']==tile['id']:
            document['tiles'][i]=tile; return save(c,document,expected_revision,audit,agent=agent)
    raise NotFound('Tile not found.')


def _select(c, ident, audit):
    before=display(c)
    if before['id']==ident: return before
    c.execute("INSERT INTO explain_display(id,explanation_id,rev) VALUES('active',?,1) ON CONFLICT(id) DO UPDATE SET explanation_id=excluded.explanation_id,rev=explain_display.rev+1",(ident,))
    after=display(c);audit('explain_display','active','update',before,after);return after


def show(c, ident, expected_revision, audit, *, agent=False):
    record=get(c,ident)
    if type(expected_revision) is not int or expected_revision!=record['revision']: raise Conflict('Explanation revision changed.')
    if record['archived']: raise Conflict('Archived explanation cannot be displayed.')
    link=record['document'].get('translation')
    if agent and link:
        source=get(c,link['source_id'])
        if source['archived'] or link['source_digest']!=digest(source['document']):
            raise Conflict('Translation is stale. Refresh it from the current source before displaying.')
    return _select(c,ident,audit)


def clear(c,audit): return _select(c,None,audit)


def revisions(c,ident,limit=30,offset=0):
    check(ident,DOC_ID,'id');_page(limit,offset)
    if not c.execute('SELECT 1 FROM explanations WHERE id=?',(ident,)).fetchone(): raise NotFound('Explanation not found.')
    return [{'revision':r[0],'archived':bool(r[1]),'created':r[2]} for r in c.execute('SELECT rev,archived,created FROM explanation_revisions WHERE id=? ORDER BY rev DESC LIMIT ? OFFSET ?',(ident,limit,offset))]


def restore(c,ident,revision,expected_revision,audit):
    old=get(c,ident); target=get(c,ident,revision)
    if type(expected_revision) is not int or expected_revision!=old['revision']: raise Conflict('Revision changed.')
    if not old['archived'] and old['document']==target['document']: return old
    if target['document'].get('translation'):
        source=get(c,source_id(ident))
        if source['archived']: raise Conflict('Restore the source before its translation.')
        if source['document']['language'].lower()==target['document']['language'].lower(): raise Conflict('Translation language matches the current source.')
    elif target['document']['language'].lower()!=old['document']['language'].lower() and any(r[0]!=ident and not r[3] for r in family_rows(c,ident)):
        raise Conflict('Archive translations before restoring a different source language.')
    return _write(c,target['document'],old,False,audit,'restore')


def archive(c,ident,expected_revision,audit):
    old=get(c,ident)
    if type(expected_revision) is not int or expected_revision!=old['revision']: raise Conflict('Revision changed.')
    if old['archived']: return old
    if ident==source_id(ident) and any(r[0]!=ident and not r[3] for r in family_rows(c,ident)):
        raise Conflict('Archive translations before archiving their source.')
    if display(c)['id']==ident: clear(c,audit)
    return _write(c,old['document'],old,True,audit,'archive')


def delete_family(c, ident, expected_revision, audit, *, permanent=False):
    """Remove an explanation and every localization from the live catalog.

    Archive variants first, within the same writer transaction. Revisions
    remain immutable and recoverable via the trusted MCP restore operation.
    Permanent deletion is reserved for an administrator-authorized browser request.
    """
    root=source_id(ident)
    record=get(c,ident)
    if type(permanent) is not bool: raise ValidationError('Invalid permanent deletion flag.')
    if type(expected_revision) is not int or expected_revision!=record['revision'] or (record['archived'] and not permanent):
        raise Conflict('Explanation changed. Reopen it before deleting.')
    rows=family_rows(c,root)
    if permanent:
        # The writer transaction covers selection, all variants, history,
        # index and ownership. Keep only the normal audit metadata.
        if display(c)['id'] in {row[0] for row in rows}:
            clear(c,audit)
        before_rows=[(row[0],metadata(get(c,row[0]))) for row in rows]
        c.execute('DELETE FROM explanation_owners WHERE source_id=?',(root,))
        for member,before in before_rows:
            c.execute('DELETE FROM explanation_fts WHERE rowid=(SELECT fts_id FROM explanations WHERE id=?)',(member,))
            c.execute('DELETE FROM explanation_revisions WHERE id=?',(member,))
            c.execute('DELETE FROM explanations WHERE id=?',(member,))
            audit('explanations',member,'purge',before,None)
        return {'id':root,'deleted':True,'permanent':True}
    for row in sorted(rows,key=lambda r:r[0]==root):
        if not row[3]:
            archive(c,row[0],row[2],audit)
    return {'id':root,'deleted':True}
