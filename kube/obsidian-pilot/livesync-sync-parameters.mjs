// Opaque database-local LiveSync metadata. CouchDB replication excludes
// _local documents. Never return the document in receipts or diagnostics.
const id = '_local/obsidian_livesync_sync_parameters';
const maxBytes = 16 * 1024;

export async function readSyncParameters(settings, request = fetch) {
  try {
    const server = new URL(settings.couchDB_URI);
    if (!['http:', 'https:'].includes(server.protocol) || server.username || server.password ||
        server.search || server.hash || !settings.couchDB_DBNAME || !settings.couchDB_USER ||
        !settings.couchDB_PASSWORD) throw Error();
    const database = `${server.toString().replace(/\/$/, '')}/${encodeURIComponent(settings.couchDB_DBNAME)}`;
    const authorization = 'Basic ' + Buffer.from(`${settings.couchDB_USER}:${settings.couchDB_PASSWORD}`).toString('base64');
    const response = await request(`${database}/${id}`, {
      method: 'GET', headers: {Accept: 'application/json', Authorization: authorization},
      redirect: 'error', signal: AbortSignal.timeout(5000),
    });
    if (!response.ok || !response.body) throw Error();
    const chunks = [];
    let total = 0;
    for await (const chunk of response.body) {
      total += chunk.byteLength;
      if (total > maxBytes) throw Error();
      chunks.push(chunk);
    }
    const document = JSON.parse(Buffer.concat(chunks).toString('utf8'));
    if (document?._id !== id || typeof document._rev !== 'string' || !document._rev ||
        typeof document.pbkdf2salt !== 'string' || !document.pbkdf2salt.trim()) throw Error();
    // Preserve only the opaque restore parameters; the destination assigns its own revision.
    const {_rev: revision, ...parameters} = document;
    return {revision, parameters};
  } catch {
    throw new Error('LIVESYNC_SYNC_PARAMETERS_UNAVAILABLE');
  }
}
