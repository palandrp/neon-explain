"use strict";
Object.assign(NEON_UI, {
  title: 'NEON // Explain', moduleLabel: 'EXPLANATIONS', roles: ['viewer','admin'],
  labels: {dashboard:'Explain',catalog:'Catalog'},
  diagnosticRoutes: ['/api/explain/display','/api/explain/document','/api/explain/catalog','/api/explain/active','/api/explain/chat'],
  diagnosticActions: ['exChatSend','exChat','exChatHistory','exChatHistoryClose','exChatClose','exChatClear','exFocus','exFollow','exOpen','exPage']
});
Object.assign(NEON_UI.guide.pages, {
  dashboard:['Active explanation','Follow the agent-controlled display or open a sheet from the catalog.'],
  catalog:['Explanation catalog','Search titles, tags and topics; open a sheet without changing the shared display.']
});
NEON_UI.topics=[['Explanation display','The agent selects an explanation through the private MCP server. Open Catalog to preview a sheet without changing the shared display.','dashboard'],['Role permissions','All authenticated roles can view sheets. Only the separately authorized MCP agent can write to the catalog. Configured local administrators can chat with the agent.',''],['Access & backups','The catalog and display are included in Core SQLite backups. MCP credentials and network attachment are host-managed.','']];
