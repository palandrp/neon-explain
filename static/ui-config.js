"use strict";
Object.assign(NEON_UI, {
  title: 'NEON // Explain', moduleLabel: 'EXPLANATIONS', roles: ['viewer','manager','admin'],
  labels: {dashboard:'Explain',catalog:'Catalog'},
  diagnosticRoutes: ['/api/explain/display','/api/explain/document','/api/explain/catalog','/api/explain/active','/api/explain/chat','/api/explain/revisions','/api/explain/export'],
  diagnosticActions: ['exChatSend','exChat','exChatHistory','exChatHistoryClose','exChatClose','exChatClear','exFocus','exFollow','exOpen','exPage','exExport']
});
Object.assign(NEON_UI.guide.pages, {
  dashboard:['Active explanation','Follow the agent-controlled display or open a sheet from the catalog.'],
  catalog:['Explanation catalog','Search titles, tags and topics; open a sheet without changing the shared display.']
});
NEON_UI.topics=[['Explanation display','The agent selects an explanation through the private MCP server. Open Catalog to preview a sheet without changing the shared display.','dashboard'],['Role permissions','All authenticated roles can view sheets. Administrators and managers can archive any explanation family; authors can archive their own. Only administrators can permanently delete a family and its revisions. Content authoring uses the separately authorized MCP agent. Administrators can download saved revisions. Configured local administrators can chat with the agent.',''],['Access & backups','The catalog and display are included in Core SQLite backups. MCP credentials and network attachment are host-managed.','']];
