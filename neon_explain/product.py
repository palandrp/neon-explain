from . import __version__

SLUG = 'neon-explain'
TITLE = 'NEON // Explain'
VERSION = __version__
DESCRIPTION = 'Local-first declarative visual explanations and agent-controlled presentation.'
COOKIE_PREFIX = 'neon_explain'
DB_FILENAME = 'neon-explain.sqlite3'
TIMEZONE = 'UTC'
SCHEMA_VERSION = 2
LEGACY_VERSIONS = ()
REQUIRES_CORE_API = 1
ROLES = ('admin', 'viewer')
TABLES = ('explanations', 'explain_display', 'explanation_revisions')
WRITE = {role: frozenset() for role in ROLES}  # Catalog writes require the independent MCP credential.
READ = {'module_audit': frozenset({'admin'})}
PERMISSIONS = [('View explanation catalog and active sheet', frozenset(ROLES)), ('Use configured local agent chat', frozenset({'admin'}))]
DOMAIN_SCHEMA = '''
CREATE TABLE IF NOT EXISTS explanations(fts_id INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, title TEXT NOT NULL, subtitle TEXT NOT NULL, language TEXT NOT NULL, tags TEXT NOT NULL CHECK(json_valid(tags)), rev INTEGER NOT NULL CHECK(rev>=1), tile_count INTEGER NOT NULL, archived INTEGER NOT NULL CHECK(archived IN (0,1)), updated TEXT NOT NULL, title_fold TEXT NOT NULL, subtitle_fold TEXT NOT NULL, tags_fold TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS explanation_status_id ON explanations(archived,id);
CREATE TABLE IF NOT EXISTS explanation_revisions(id TEXT NOT NULL REFERENCES explanations(id), rev INTEGER NOT NULL CHECK(rev>=1), document TEXT NOT NULL CHECK(json_valid(document)), archived INTEGER NOT NULL CHECK(archived IN (0,1)), created TEXT NOT NULL, PRIMARY KEY(id,rev));
CREATE VIRTUAL TABLE IF NOT EXISTS explanation_fts USING fts5(body, tokenize='trigram');
CREATE TABLE IF NOT EXISTS explain_display(id TEXT PRIMARY KEY CHECK(id='active'), explanation_id TEXT REFERENCES explanations(id), rev INTEGER NOT NULL DEFAULT 1);
'''
ADAPTER = 'neon_explain.domain'
ETL = None
STATIC_ASSETS = {'/ui-config.js':'ui-config.js', '/explain.css':'explain.css', '/visual-assets.js':'visual-assets.js', '/visual-assets.css':'visual-assets.css', '/diagrams.js':'diagrams.js', '/diagrams.css':'diagrams.css', '/charts.js':'charts.js', '/charts.css':'charts.css', '/renderer.js':'renderer.js', '/chat.js':'chat.js', '/app.js':'app.js'}
DIAGNOSTIC_ROUTES = ('/api/explain/display', '/api/explain/document', '/api/explain/catalog','/api/explain/active')
