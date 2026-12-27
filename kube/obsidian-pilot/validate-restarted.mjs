// Operator diagnostic. URL/token/expected hash arrive on stdin, never argv/logs.
import {createHash} from 'node:crypto';
import {connectMcp} from './mcp-client.mjs';
let stage = 'read-private-input';
function demand(value) { if (!value) throw new Error('RESTART_VALIDATION_REFUSED'); }
async function main() {
  let input = '';
  for await (const chunk of process.stdin) input += chunk;
  const {origin, token, expectedNoteHash} = JSON.parse(input);
  demand((origin === 'http://127.0.0.1:18000' || origin === 'https://obsidian-pilot.tail55ae3f.ts.net') &&
    typeof token === 'string' && token.length >= 32 && /^[0-9a-f]{64}$/.test(expectedNoteHash));
  input = '';
  stage = 'wait-for-health-routing';
  const deadline = Date.now() + 60000;
  let healthy = false;
  while (Date.now() < deadline) {
    const response = await fetch(origin + '/healthz', {signal: AbortSignal.timeout(10000)});
    healthy = response.status === 200;
    demand(healthy || [502, 503].includes(response.status));
    await response.body?.cancel();
    if (healthy) break;
    await new Promise(resolve => setTimeout(resolve, 500));
  }
  demand(healthy);
  stage = 'negative-auth';
  const initialize = {jsonrpc: '2.0', id: 1, method: 'initialize', params: {protocolVersion: '2025-03-26',
    capabilities: {}, clientInfo: {name: 'controlled-restart-check', version: '1'}}};
  for (const bearer of [null, 'deliberately-invalid-recovery-token']) {
    const response = await fetch(origin + '/mcp', {method: 'POST', signal: AbortSignal.timeout(15000),
      headers: {Accept: 'application/json, text/event-stream', 'Content-Type': 'application/json',
        ...(bearer ? {Authorization: 'Bearer ' + bearer} : {})}, body: JSON.stringify(initialize)});
    demand(response.status === 401); await response.body?.cancel();
  }
  stage = 'authenticated-read-only-tools';
  const client = await connectMcp(origin + '/mcp', token);
  try {
    const tools = await client.tools(), names = new Set(tools.map(tool => tool.name));
    demand(['vault_list_notes', 'vault_read_note', 'vault_search'].every(name => names.has(name)));
    demand(!['vault_write_note', 'vault_patch_note', 'vault_update_properties', 'vault_delete_note',
      'vault_move_note', 'vault_create_task', 'vault_update_task'].some(name => names.has(name)));
    stage = 'exact-note-content-inventory';
    const listing = await client.call('vault_list_notes', {});
    demand(Array.isArray(listing) && listing.length === 100);
    const paths = listing.map(value => typeof value === 'string' ? value : value.path);
    demand(paths.every(value => typeof value === 'string') && new Set(paths).size === 100);
    const hashes = []; let canary;
    for (const path of paths) {
      const content = await client.call('vault_read_note', {path});
      demand(typeof content === 'string');
      hashes.push([path, createHash('sha256').update(Buffer.from(content, 'utf8')).digest('hex')]);
      canary ||= content.match(/pilotcanary[0-9a-f]{24}/)?.[0];
    }
    const actualHash = createHash('sha256').update(JSON.stringify(hashes.sort(([a], [b]) => a.localeCompare(b)))).digest('hex');
    demand(actualHash === expectedNoteHash && canary);
    stage = 'full-text-index-health';
    const start = Date.now(); let indexed = false;
    while (Date.now() - start < 30000) {
      const found = await client.call('vault_search', {query: canary, limit: 100, snippet_tokens: 1});
      indexed = found.total === 100 && found.results?.length === 100 && found.search_mode === 'fts' && found.reranked === false;
      if (indexed) break;
      await new Promise(resolve => setTimeout(resolve, 500));
    }
    demand(indexed);
    console.log(JSON.stringify({origin, health200: true, missingWrongBearer401: true,
      currentBearerAuthenticated: true, readOnlyMutationToolsAbsent: true, toolCount: tools.length,
      exactNotesRead: 100, noteContentInventorySHA256: actualHash, all100IndexedWithFTS: true,
      noteMutationPerformed: false}));
  } finally { await client.close(); }
}
main().catch(() => { console.error('RESTART_VALIDATION_REFUSED stage=' + stage); process.exit(1); });
