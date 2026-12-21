from types import SimpleNamespace
from neon_visual import version_info
from . import __version__
from .catalog_schema import DOMAIN_SCHEMA, TABLES
from .chat_diagnostics import SAFE_ERRORS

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
SCHEMA_VERSION = 4
LEGACY_VERSIONS = ()
REQUIRES_CORE_API = 1
ROLES = ('admin', 'manager', 'viewer')
WRITE = {role: frozenset() for role in ROLES}  # Explicit domain routes authorize catalog management.
READ = {'module_audit': frozenset({'admin'})}
PERMISSIONS = [('View explanation catalog and active sheet', frozenset(ROLES)), ('Use configured local agent chat', frozenset({'admin'})), ('Download explanation revisions', frozenset({'admin'})), ('Delete any explanation', frozenset({'admin','manager'})), ('Delete own explanations', frozenset(ROLES))]
ADAPTER = 'neon_explain.domain'
ETL = None
STATIC_ASSETS = {'/ui-config.js':'ui-config.js', '/tiles.css':'../visual/static/tiles.css', '/explain.css':'explain.css', '/visual-assets.js':'../visual/static/visual-assets.js', '/visual-assets.css':'../visual/static/visual-assets.css', '/diagrams.js':'../visual/static/diagrams.js', '/diagrams.css':'../visual/static/diagrams.css', '/charts.js':'../visual/static/charts.js', '/charts.css':'../visual/static/charts.css', '/renderer.js':'../visual/static/renderer.js', '/tile-layout.css':'../visual/static/tile-layout.css', '/sheet-layout.css':'../visual/static/sheet-layout.css', '/tile-layout.js':'../visual/static/tile-layout.js', '/sheet-layout.js':'../visual/static/sheet-layout.js', '/semantic-layout.js':'../visual/static/semantic-layout.js', '/joint-layout.js':'../visual/static/joint-layout.js', '/formation-layout.js':'../visual/static/formation-layout.js', '/camera.js':'../visual/static/camera.js', '/spatial-canvas.css':'../visual/static/spatial-canvas.css', '/spatial-canvas.js':'../visual/static/spatial-canvas.js', '/chat.js':'chat.js', '/scroll-diagnostics.js':'scroll-diagnostics.js', '/app.js':'app.js'}
DIAGNOSTIC_ROUTES = ('/api/explain/display', '/api/explain/document', '/api/explain/catalog','/api/explain/active', '/api/explain/chat', '/api/explain/revisions', '/api/explain/export')
# Extend Core's existing opt-in metadata capture, never its payload fields.
diagnostics = SimpleNamespace(
    SAFE_ERRORS=SAFE_ERRORS,
    MODULES=frozenset(('neon_core.db', 'neon_core.web', 'neon_core.access', 'neon_core.import_ui',
                       'neon_explain.domain', 'neon_explain.chat', 'neon_explain.chat_context',
                       'neon_explain.chat_progress', 'neon_explain.http_input')),
    FUNCTIONS=frozenset('handle_request require payload send transaction connect save delete audit backup can_read matrix handle handle_chat read_json_body normalize reply history gateway_messages completion'.split()),
    UI_FUNCTIONS=frozenset('load render renderView showModal editUser exChatSend exChatTooLong exChatContextFailed exChatRequestFailed exChatWatchdog exChatApplyFailed exChatComplete exChatOutcomeFailed'.split()),
    UI_ERROR_FUNCTIONS=frozenset('exChatTooLong exChatContextFailed exChatRequestFailed exChatWatchdog exChatApplyFailed exChatOutcomeFailed'.split()),
    UI_TARGETS=frozenset('dashboard audit users help diagnostics nav close useredit refresh search form submit control logout catalog exChatSend exChat exChatHistory exChatHistoryClose exChatClose exChatClear exFocus exFollow exOpen exPage exExport'.split()),
)
