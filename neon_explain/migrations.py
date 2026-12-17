"""Offline product migrations; run before Core accepts connections."""
import os
import sqlite3
from contextlib import closing

from .catalog_schema import BASE_SCHEMA, OWNER_SCHEMA

CURRENT_VERSION = 4
OLD_ROLES = ('admin', 'viewer')
NEW_ROLES = ('admin', 'manager', 'viewer')


def schema_sql(db, version):
    roles = OLD_ROLES if version == 2 else NEW_ROLES
    domain = BASE_SCHEMA + (OWNER_SCHEMA if version >= 4 else '')
    return db.CORE_SCHEMA.replace('{roles}', ','.join(repr(r) for r in roles)) + domain + db.NAME_SCHEMA


def check_version(db, connection, version):
    if connection.execute('PRAGMA user_version').fetchone()[0] != version:
        raise ValueError('Unexpected database version.')
    with closing(sqlite3.connect(':memory:')) as expected:
        expected.executescript(schema_sql(db, version))
        query = "SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name"
        if [tuple(r) for r in connection.execute(query)] != [tuple(r) for r in expected.execute(query)]:
            raise ValueError('Database schema does not match the expected migration source.')
    if connection.execute('PRAGMA integrity_check').fetchone()[0] != 'ok' or connection.execute('PRAGMA foreign_key_check').fetchone():
        raise ValueError('Database integrity check failed.')


def migrate_roles(db, c):
    # With foreign keys off and legacy rename enabled, references and the
    # directory view keep pointing to users. Preserve the exact Core DDL.
    c.execute('ALTER TABLE users RENAME TO explain_migration_users')
    statement = schema_sql(db, 3).split(';')[0].strip()
    c.execute(statement)
    c.execute('INSERT INTO users SELECT * FROM explain_migration_users')
    c.execute('DROP TABLE explain_migration_users')


def migrate():
    from neon_core import db
    if not db.DB.exists():
        return
    os.umask(0o077)
    with closing(db.connect()) as c:
        c.execute('PRAGMA foreign_keys=OFF')
        c.execute('PRAGMA legacy_alter_table=ON')
        c.execute('BEGIN IMMEDIATE')
        try:
            version = c.execute('PRAGMA user_version').fetchone()[0]
            if version in (0, CURRENT_VERSION):
                c.rollback()
                return
            if version not in (2,3):
                raise ValueError('Unsupported database migration source.')
            check_version(db, c, version)
            # A second read connection sees the committed pre-migration state
            # while this connection holds the writer reservation.
            folder = db.DATA / 'backups'
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            path = folder / (f'pre-v{version+1}-' + db.uid() + '.sqlite3')
            tmp = path.with_suffix('.tmp')
            try:
                with closing(db.connect()) as source, closing(sqlite3.connect(tmp)) as dest:
                    source.backup(dest)
                    check_version(db, dest, version)
                tmp.chmod(0o600)
                tmp.replace(path)
            finally:
                tmp.unlink(missing_ok=True)
            if version==2:
                migrate_roles(db, c)
                c.execute('PRAGMA user_version=3')
                check_version(db,c,3)
            for statement in OWNER_SCHEMA.split(';'):
                if statement.strip(): c.execute(statement)
            c.execute('PRAGMA user_version=4')
            db.check_snapshot(c)
            c.commit()
        except BaseException:
            c.rollback()
            raise
