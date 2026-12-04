"""Document storage, immutable revisions and indexed discovery."""
import json
from datetime import datetime, timezone
from .schema import SLUG, check, validate, ValidationError

CATALOG_LIMIT = 100  # Maximum search page size.

class Conflict(ValueError): pass
class NotFound(ValueError): pass


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def get(c, ident, revision=None):
    check(ident, SLUG, 'id')
    if revision is not None and (type(revision) is not int or revision < 1):
        raise ValidationError('Invalid revision.')
    row = c.execute('SELECT r.document,r.rev,r.archived FROM explanation_revisions r JOIN explanations e ON e.id=r.id WHERE r.id=? AND r.rev=coalesce(?,e.rev)', (ident, revision)).fetchone()
    if not row: raise NotFound('Explanation or revision not found.')
    return {'document': json.loads(row[0]), 'revision': row[1], 'archived': bool(row[2])}


def metadata(record):
    d=record['document']
    return {k:d[k] for k in ('id','title','subtitle','language','tags')} | {'revision':record['revision'],'tile_count':len(d['tiles']),'archived':record['archived']}


def _text(value):
    if isinstance(value,str): yield value
    elif isinstance(value,list):
        for item in value: yield from _text(item)
    elif isinstance(value,dict):
        for item in value.values(): yield from _text(item)


def _page(limit, offset):
    if type(limit) is not int or not 1<=limit<=CATALOG_LIMIT or type(offset) is not int or not 0<=offset<=2**31-1:
        raise ValidationError('Invalid page limit or offset.')


def search(c, query='', limit=30, offset=0, include_archived=False):
    _page(limit, offset)
    if type(include_archived) is not bool: raise ValidationError('Invalid archive filter.')
    if not isinstance(query,str) or len(query)>200 or any(0xD800<=ord(ch)<=0xDFFF or ord(ch)<32 for ch in query):
        raise ValidationError('Invalid search query.')
    phrase=' '.join(query.casefold().split()); tokens=phrase.split()
    cols='e.id,e.title,e.subtitle,e.language,e.tags,e.rev,e.tile_count,e.archived'
    if not tokens:
        rows=c.execute(f'SELECT {cols} FROM explanations e WHERE '+('1' if include_archived else 'e.archived=0')+' ORDER BY e.id LIMIT ? OFFSET ?', (limit,offset))
    else:
        # FTS5 trigram filters substrings of three or more Unicode characters.
        # Short terms use a bounded per-row text predicate, never parse JSON.
        long=[t for t in tokens if len(t)>=3]; short=[t for t in tokens if len(t)<3]
        filters=['1' if include_archived else 'e.archived=0']; params=[]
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
        rows=c.execute(f'SELECT {cols}, {rank} AS score FROM explanation_fts f JOIN explanations e ON e.fts_id=f.rowid WHERE '+ ' AND '.join(filters)+' ORDER BY score DESC,e.id LIMIT ? OFFSET ?',(*scores,*params,limit,offset))
    return [{'id':r[0],'title':r[1],'subtitle':r[2],'language':r[3],'tags':json.loads(r[4]),'revision':r[5],'tile_count':r[6],'archived':bool(r[7])} for r in rows]


def display(c):
    row=c.execute("SELECT d.explanation_id,e.rev,d.rev FROM explain_display d LEFT JOIN explanations e ON e.id=d.explanation_id WHERE d.id='active'").fetchone()
    return {'id':row[0],'revision':row[1],'display_revision':row[2]} if row else {'id':None,'revision':None,'display_revision':0}


def active(c):
    marker=display(c)
    return {'display':marker,'explanation':get(c,marker['id']) if marker['id'] else None}


def _write(c, document, old, archived, audit, action):
    ident=document['id']; revision=old['revision']+1 if old else 1
    timestamp=now(); encoded=encode(document)
    values=(ident,document['title'],document['subtitle'],document['language'],encode(document['tags']),revision,len(document['tiles']),int(archived),timestamp,document['title'].casefold(),document['subtitle'].casefold(),' '.join(document['tags']).casefold())
    c.execute('INSERT INTO explanations(id,title,subtitle,language,tags,rev,tile_count,archived,updated,title_fold,subtitle_fold,tags_fold) VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET title=excluded.title,subtitle=excluded.subtitle,language=excluded.language,tags=excluded.tags,rev=excluded.rev,tile_count=excluded.tile_count,archived=excluded.archived,updated=excluded.updated,title_fold=excluded.title_fold,subtitle_fold=excluded.subtitle_fold,tags_fold=excluded.tags_fold',values)
    c.execute('INSERT INTO explanation_revisions(id,rev,document,archived,created) VALUES(?,?,?,?,?)',(ident,revision,encoded,int(archived),timestamp))
    rowid=c.execute('SELECT fts_id FROM explanations WHERE id=?',(ident,)).fetchone()[0]
    c.execute('DELETE FROM explanation_fts WHERE rowid=?',(rowid,))
    c.execute('INSERT INTO explanation_fts(rowid,body) VALUES(?,?)',(rowid,' '.join(_text(document)).casefold()))
    new={'document':document,'revision':revision,'archived':archived}
    audit('explanations',ident,action,metadata(old) if old else None,metadata(new))
    return new


def save(c, document, expected_revision, audit):
    validate(document)
    if expected_revision is not None and (type(expected_revision) is not int or expected_revision<1): raise ValidationError('Invalid expected revision.')
    try: old=get(c,document['id'])
    except NotFound: old=None
    if old is None:
        if expected_revision is not None: raise Conflict('New explanation requires expected_revision=null.')
    elif old['revision']!=expected_revision: raise Conflict('Revision changed. Read current explanation and retry.')
    elif old['archived']: raise Conflict('Restore archived explanation before editing.')
    if old and old['document']==document: return old
    return _write(c,document,old,False,audit,'update' if old else 'create')


def replace_tile(c, ident, tile, expected_revision, audit):
    old=get(c,ident)
    if type(expected_revision) is not int or expected_revision!=old['revision']: raise Conflict('Revision changed. Read current explanation and retry.')
    if not isinstance(tile,dict) or not isinstance(tile.get('id'),str): raise ValidationError('Tile id required.')
    document=json.loads(encode(old['document']))
    for i,current in enumerate(document['tiles']):
        if current['id']==tile['id']:
            document['tiles'][i]=tile; return save(c,document,expected_revision,audit)
    raise NotFound('Tile not found.')


def _select(c, ident, audit):
    before=display(c)
    if before['id']==ident: return before
    c.execute("INSERT INTO explain_display(id,explanation_id,rev) VALUES('active',?,1) ON CONFLICT(id) DO UPDATE SET explanation_id=excluded.explanation_id,rev=explain_display.rev+1",(ident,))
    after=display(c);audit('explain_display','active','update',before,after);return after


def show(c, ident, expected_revision, audit):
    record=get(c,ident)
    if type(expected_revision) is not int or expected_revision!=record['revision']: raise Conflict('Explanation revision changed.')
    if record['archived']: raise Conflict('Archived explanation cannot be displayed.')
    return _select(c,ident,audit)


def clear(c,audit): return _select(c,None,audit)


def revisions(c,ident,limit=30,offset=0):
    check(ident,SLUG,'id');_page(limit,offset)
    if not c.execute('SELECT 1 FROM explanations WHERE id=?',(ident,)).fetchone(): raise NotFound('Explanation not found.')
    return [{'revision':r[0],'archived':bool(r[1]),'created':r[2]} for r in c.execute('SELECT rev,archived,created FROM explanation_revisions WHERE id=? ORDER BY rev DESC LIMIT ? OFFSET ?',(ident,limit,offset))]


def restore(c,ident,revision,expected_revision,audit):
    old=get(c,ident); target=get(c,ident,revision)
    if type(expected_revision) is not int or expected_revision!=old['revision']: raise Conflict('Revision changed.')
    if not old['archived'] and old['document']==target['document']: return old
    return _write(c,target['document'],old,False,audit,'restore')


def archive(c,ident,expected_revision,audit):
    old=get(c,ident)
    if type(expected_revision) is not int or expected_revision!=old['revision']: raise Conflict('Revision changed.')
    if old['archived']: return old
    if display(c)['id']==ident: clear(c,audit)
    return _write(c,old['document'],old,True,audit,'archive')
