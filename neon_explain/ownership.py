"""Account-bound ownership metadata; never part of the portable document."""
from . import catalog


def account_by_email(c,email):
    row=c.execute('SELECT id FROM users WHERE email=? AND enabled=1',(email.strip().lower(),)).fetchone()
    if row is None: raise ValueError('An enabled account with that email is required.')
    return row[0]


def may_delete(c,user,ident):
    return user['role'] in ('admin','manager') or (user.get('id') is not None and catalog.owner(c,ident)==user['id'])


def annotate(c, record, user=None):
    """Resolve the current display name; do not expose account email to readers."""
    owner=record.get('owner_id')
    row=c.execute("SELECT trim(first_name || ' ' || last_name) FROM user_directory WHERE id=?",(owner,)).fetchone() if owner else None
    return record | {'author_name': (row[0] or 'Unnamed author') if row else None,
                     'can_delete': bool(user and not record.get('archived') and
                                        (user['role'] in ('admin','manager') or (owner is not None and owner==user.get('id'))))}


def claim_existing(c,email,audit,*,apply=False):
    """Assign only unowned families and configure a trusted service default.

    A repeat for the same account is harmless. Never overwrite another owner.
    """
    owner=account_by_email(c,email)
    default=catalog.default_owner(c)
    if default is not None and default!=owner:
        raise ValueError('A different service owner is already configured.')
    rows=[r[0] for r in c.execute(
        "SELECT e.id FROM explanations e LEFT JOIN explanation_owners o ON o.source_id=e.id "
        "WHERE instr(e.id,'--l10n--')=0 AND o.source_id IS NULL ORDER BY e.id")]
    if apply:
        for ident in rows:
            c.execute('INSERT INTO explanation_owners(source_id,owner_id) VALUES(?,?)',(ident,owner))
            audit('explanation_owners',ident,'assign',None,{'owner_id':owner})
        if default is None:
            c.execute("INSERT INTO explain_owner_default(id,owner_id) VALUES('default',?)",(owner,))
            audit('explain_owner_default','default','assign',None,{'owner_id':owner})
    return len(rows)
