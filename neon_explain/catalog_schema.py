"""SQLite schema owned by the document catalog; exposed to the Core lifecycle."""
TABLES = ('explanations', 'explain_display', 'explanation_revisions', 'explanation_owners', 'explain_owner_default')
BASE_SCHEMA = '''
CREATE TABLE IF NOT EXISTS explanations(fts_id INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, title TEXT NOT NULL, subtitle TEXT NOT NULL, language TEXT NOT NULL, tags TEXT NOT NULL CHECK(json_valid(tags)), rev INTEGER NOT NULL CHECK(rev>=1), tile_count INTEGER NOT NULL, archived INTEGER NOT NULL CHECK(archived IN (0,1)), updated TEXT NOT NULL, title_fold TEXT NOT NULL, subtitle_fold TEXT NOT NULL, tags_fold TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS explanation_status_id ON explanations(archived,id);
CREATE TABLE IF NOT EXISTS explanation_revisions(id TEXT NOT NULL REFERENCES explanations(id), rev INTEGER NOT NULL CHECK(rev>=1), document TEXT NOT NULL CHECK(json_valid(document)), archived INTEGER NOT NULL CHECK(archived IN (0,1)), created TEXT NOT NULL, PRIMARY KEY(id,rev));
CREATE VIRTUAL TABLE IF NOT EXISTS explanation_fts USING fts5(body, tokenize='trigram');
CREATE TABLE IF NOT EXISTS explain_display(id TEXT PRIMARY KEY CHECK(id='active'), explanation_id TEXT REFERENCES explanations(id), rev INTEGER NOT NULL DEFAULT 1);
'''

OWNER_SCHEMA = '''
CREATE TABLE IF NOT EXISTS explanation_owners(source_id TEXT PRIMARY KEY REFERENCES explanations(id), owner_id TEXT NOT NULL REFERENCES users(id));
CREATE TABLE IF NOT EXISTS explain_owner_default(id TEXT PRIMARY KEY CHECK(id='default'), owner_id TEXT NOT NULL REFERENCES users(id));
'''
DOMAIN_SCHEMA = BASE_SCHEMA + OWNER_SCHEMA
