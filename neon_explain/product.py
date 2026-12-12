from neon_visual import version_info
from . import __version__
from .catalog_schema import DOMAIN_SCHEMA, TABLES

SLUG = 'neon-explain'
TITLE = 'NEON // Explain'
VERSION = __version__
_visual = version_info()
COMPONENT_VERSIONS = ({'name': 'Visual', 'version': _visual['visual_version'],
                       'api': _visual['visual_api'], 'schema_version': _visual['visual_schema_version']},)
DESCRIPTION = 'Local-first declarative visual explanations and agent-controlled presentation.'
COOKIE_PREFIX = 'neon_explain'
DB_FILENAME = 'neon-explain.sqlite3'
TIMEZONE = 'UTC'
SCHEMA_VERSION = 2
LEGACY_VERSIONS = ()
REQUIRES_CORE_API = 1
ROLES = ('admin', 'viewer')
WRITE = {role: frozenset() for role in ROLES}  # Catalog writes require the independent MCP credential.
READ = {'module_audit': frozenset({'admin'})}
PERMISSIONS = [('View explanation catalog and active sheet', frozenset(ROLES)), ('Use configured local agent chat', frozenset({'admin'}))]
ADAPTER = 'neon_explain.domain'
ETL = None
STATIC_ASSETS = {'/ui-config.js':'ui-config.js', '/tiles.css':'../visual/static/tiles.css', '/explain.css':'explain.css', '/visual-assets.js':'../visual/static/visual-assets.js', '/visual-assets.css':'../visual/static/visual-assets.css', '/diagrams.js':'../visual/static/diagrams.js', '/diagrams.css':'../visual/static/diagrams.css', '/charts.js':'../visual/static/charts.js', '/charts.css':'../visual/static/charts.css', '/renderer.js':'../visual/static/renderer.js', '/tile-layout.css':'../visual/static/tile-layout.css', '/sheet-layout.css':'../visual/static/sheet-layout.css', '/tile-layout.js':'../visual/static/tile-layout.js', '/sheet-layout.js':'../visual/static/sheet-layout.js', '/semantic-layout.js':'../visual/static/semantic-layout.js', '/joint-layout.js':'../visual/static/joint-layout.js', '/chat.js':'chat.js', '/app.js':'app.js'}
DIAGNOSTIC_ROUTES = ('/api/explain/display', '/api/explain/document', '/api/explain/catalog','/api/explain/active')
