// Read-only remote audit and RAM-only PouchDB open. NO replication/daemon/repair.
import * as fs from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {createRequire} from 'node:module';
import {realpathSync} from 'node:fs';
import {pathToFileURL} from 'node:url';

function demand(value) { if (!value) throw new Error('SYNC_RECONCILIATION_REFUSED'); }
export function revisionInventory(changes) {
  const result = new Map();
  demand(Array.isArray(changes));
  for (const row of changes) {
    demand(typeof row.id === 'string' && Array.isArray(row.changes) && row.changes.length > 0);
    if (row.id.startsWith('_')) continue; // local/design documents are not vault replication state
    demand(row.changes.length === 1 && typeof row.changes[0].rev === 'string' && !result.has(row.id));
    result.set(row.id, {rev: row.changes[0].rev, deleted: row.deleted === true});
  }
  return [...result].sort(([a], [b]) => a.localeCompare(b));
}
export function compareInventories(local, remote) {
  const left = revisionInventory(local), right = revisionInventory(remote);
  demand(JSON.stringify(left) === JSON.stringify(right));
  return {documents: left.length, deleted: left.filter(([, value]) => value.deleted).length,
    revisionInventorySHA256: createHash('sha256').update(JSON.stringify(left)).digest('hex')};
}
export function requireStableRemote(before, changes, after) {
  // CouchDB sequence tokens are opaque. _changes and database-info can encode
  // equivalent shard positions differently; never compare/parse tokens across
  // those endpoints. Compare database-info with itself around a complete feed.
  demand(before.update_seq !== undefined && JSON.stringify(before.update_seq) === JSON.stringify(after.update_seq) &&
    changes.last_seq !== undefined && changes.pending === 0 && Array.isArray(changes.results) &&
    Number.isSafeInteger(after.doc_count) && Number.isSafeInteger(after.doc_del_count) &&
    changes.results.length === after.doc_count + after.doc_del_count);
}
export function checkPhysicalNote(doc, info, physicalBytes, databaseBytes) {
  demand(info.size === doc.size && Number.isFinite(doc.mtime) && Number.isFinite(info.mtimeMs) &&
    Buffer.isBuffer(physicalBytes) && Buffer.isBuffer(databaseBytes) && physicalBytes.equals(databaseBytes));
  // Byte-identical metadata drift is a reviewed reconciliation case, not a
  // missing/stale-content bypass. No content-changing drift is permitted.
  return Math.abs(info.mtimeMs - doc.mtime) >= 2;
}
async function json(file) { return JSON.parse(await fs.readFile(file, 'utf8')); }
export async function tree(root) {
  const hash = createHash('sha256'); let bytes = 0;
  async function walk(relative) {
    const file = root + (relative ? '/' + relative : ''), info = await fs.lstat(file);
    demand(info.isDirectory() || (info.isFile() && info.nlink === 1));
    hash.update(JSON.stringify([relative, info.mode & 0o777, info.isDirectory(), info.size]));
    if (info.isDirectory()) {
      // Directory byte sizes differ on tmpfs/NFS; compare paths/modes/files instead.
      for (const child of (await fs.readdir(file)).sort()) await walk(relative ? relative + '/' + child : child);
    } else {
      bytes += info.size; demand(bytes < 128 * 1024 * 1024);
      hash.update(createHash('sha256').update(await fs.readFile(file)).digest('hex'));
    }
  }
  await walk(''); return hash.digest('hex');
}
let stage = 'verify-readonly-mounts';
async function main() {
  process.umask(0o077);
  demand(process.getuid() === 1000 && process.env.NODE_NAME === 'bletchley002');
  const mountinfo = await fs.readFile('/proc/self/mountinfo', 'utf8');
  for (const [location, source] of [
    ['/sources/vault', 'lynott:/volume1/kubedata1/obsidian-pilot-vault-pvc-32394d18-6b21-4a56-a542-d5578b4b96bb/vault'],
    ['/sources/livesync', 'lynott:/volume1/kubedata1/obsidian-pilot-livesync-state-pvc-6cfaf67b-9fa1-487e-a6e2-dd9200a32f98/state']]) {
    const rows = mountinfo.split('\n').filter(line => line.split(' ')[4] === location);
    demand(rows.length === 1 && rows[0].split(' ')[5].split(',').includes('ro'));
    const fields = rows[0].split(' - ')[1].split(' ');
    demand(['nfs', 'nfs4'].includes(fields[0]) && fields[1] === source);
  }
  demand(mountinfo.split('\n').some(line => line.split(' ')[4] === '/workspace' && line.includes(' - tmpfs ')));
  demand((await fs.readFile('/proc/swaps', 'utf8')).trim().split('\n').length === 1);
  demand((await json('/sources/vault/.pilot-vault.json')).vault === 'obsidian-pilot');
  demand((await json('/sources/livesync/.pilot-sync-state.json')).vault === 'obsidian-pilot');
  const settings = await json('/sources/livesync/.livesync/settings.json');
  const credentials = await json('/credentials/credentials.json');
  demand(settings.couchDB_URI === 'http://couchdb-couchdb.couchdb.svc.cluster.local:5984' &&
    settings.couchDB_DBNAME === 'obsidian-pilot' && credentials.database === 'obsidian-pilot' &&
    settings.couchDB_USER === credentials.username && settings.couchDB_PASSWORD === credentials.password &&
    settings.passphrase === credentials.e2eePassphrase && settings.encrypt === true && settings.liveSync === true &&
    settings.isConfigured === true && settings.resolveConflictsByNewerFile === false);
  const observed = await json('/sources/livesync/.guard-observed-files.json');
  demand(observed.observed['/vault/.livesync-snapshot.json'] === true);
  const queue = await json('/sources/vault/.livesync-snapshot.json');
  demand(Array.isArray(queue) && queue.length === 0);
  // Require parseable reconciliation state; never permit upstream's empty-map fallback.
  for (const name of ['keyvalue-db', 'local-storage']) {
    demand(typeof await json(`/sources/livesync/.livesync/runtime/${name}.json`) === 'object');
  }
  const beforeVault = await tree('/sources/vault'), beforeSync = await tree('/sources/livesync');
  demand((await fs.stat('/sources/livesync/headless-vault-livesync-v2/CURRENT')).size > 0);
  await fs.mkdir('/workspace/private', {mode: 0o700});
  await fs.cp('/sources/livesync', '/workspace/private/sync', {recursive: true, errorOnExist: true, force: false});
  let db;
  try {
    stage = 'open-ram-only-pouchdb';
    const require = createRequire(process.cwd() + '/package.json');
    const PouchDB = require('pouchdb-core').plugin(require('pouchdb-adapter-leveldb'));
    db = new PouchDB('/workspace/private/sync/headless-vault-livesync-v2', {adapter: 'leveldb', auto_compaction: false});
    const local = await db.changes({since: 0, style: 'all_docs', include_docs: false});
    stage = 'read-stable-remote-inventory';
    const base = settings.couchDB_URI + '/obsidian-pilot';
    async function remote(suffix) {
      const response = await fetch(base + suffix, {headers: {Authorization: 'Basic ' +
        Buffer.from(credentials.username + ':' + credentials.password).toString('base64')}, signal: AbortSignal.timeout(15000)});
      demand(response.status === 200);
      return response.json();
    }
    stage = 'read-remote-database-info';
    const before = await remote('');
    stage = 'read-remote-changes';
    const remoteChanges = await remote('/_changes?since=0&style=all_docs&feed=normal');
    stage = 'require-stable-remote-sequence';
    const after = await remote('');
    requireStableRemote(before, remoteChanges, after);
    stage = 'require-equal-local-remote-revisions';
    const localMap = new Map(local.results.filter(row => !row.id.startsWith('_')).map(row => [row.id, row]));
    const remoteMap = new Map(remoteChanges.results.filter(row => !row.id.startsWith('_')).map(row => [row.id, row]));
    const diagnostic = {localUserDocuments: localMap.size, remoteUserDocuments: remoteMap.size,
      localOnly: [...localMap.keys()].filter(id => !remoteMap.has(id)).length,
      remoteOnly: [...remoteMap.keys()].filter(id => !localMap.has(id)).length,
      differingRevisions: [...localMap].filter(([id, row]) => remoteMap.has(id) &&
        JSON.stringify(row.changes) !== JSON.stringify(remoteMap.get(id).changes)).length,
      localConflicts: [...localMap.values()].filter(row => row.changes.length !== 1).length,
      remoteConflicts: [...remoteMap.values()].filter(row => row.changes.length !== 1).length};
    if (diagnostic.localOnly || diagnostic.remoteOnly || diagnostic.differingRevisions ||
        diagnostic.localConflicts || diagnostic.remoteConflicts) console.log(JSON.stringify({reconciliationDiagnostic: diagnostic}));
    const revisions = compareInventories(local.results, remoteChanges.results);
    stage = 'compare-main-note-inventory-to-physical-vault';
    const documents = await db.allDocs({include_docs: true, conflicts: true});
    const notes = documents.rows.map(row => row.doc).filter(doc => ['plain', 'newnote'].includes(doc?.type) && doc.deleted !== true);
    const physical = [];
    async function walk(relative) {
      for (const name of await fs.readdir('/sources/vault/' + relative)) {
        if (name.startsWith('.')) continue;
        const path = relative ? relative + '/' + name : name;
        const info = await fs.lstat('/sources/vault/' + path);
        if (info.isDirectory()) await walk(path);
        else { demand(info.isFile() && name.endsWith('.md')); physical.push(path); }
      }
    }
    await walk('');
    const pathSet = new Set(physical);
    let missingPhysical = 0, sizeMismatches = 0, mtimeMismatches = 0, maxMtimeDeltaMs = 0;
    for (const doc of notes) {
      if (!pathSet.has(doc.path)) { missingPhysical++; continue; }
      const info = await fs.stat('/sources/vault/' + doc.path);
      if (info.size !== doc.size) sizeMismatches++;
      const delta = Math.abs(info.mtimeMs - doc.mtime);
      if (!Number.isFinite(delta) || delta >= 2) mtimeMismatches++;
      if (Number.isFinite(delta)) maxMtimeDeltaMs = Math.max(maxMtimeDeltaMs, delta);
    }
    if (notes.length !== 100 || physical.length !== 100 || missingPhysical || sizeMismatches) {
      console.log(JSON.stringify({physicalInventoryDiagnostic: {notes: notes.length, physical: physical.length,
        missingPhysical, sizeMismatches, mtimeMismatches, maxMtimeDeltaMs}}));
    }
    demand(notes.length === 100 && physical.length === 100);
    demand(JSON.stringify(notes.map(doc => doc.path).sort()) === JSON.stringify(physical.sort()));
    let mtimeOnlyDriftCount = 0;
    const noteHashes = [];
    for (const doc of notes) {
      demand(!doc._conflicts?.length);
      demand(doc.type === 'plain' && Array.isArray(doc.children));
      const chunks = [];
      for (const id of doc.children) {
        demand(typeof id === 'string');
        const chunk = doc.eden?.[id] ?? await db.get(id, {conflicts: true});
        demand(typeof chunk.data === 'string' && !chunk._conflicts?.length && chunk._deleted !== true);
        chunks.push(chunk.data);
      }
      const info = await fs.stat('/sources/vault/' + doc.path);
      const bytes = await fs.readFile('/sources/vault/' + doc.path);
      const drift = checkPhysicalNote(doc, info, bytes, Buffer.from(chunks.join(''), 'utf8'));
      noteHashes.push([doc.path, createHash('sha256').update(bytes).digest('hex')]);
      if (drift) mtimeOnlyDriftCount++;
    }
    await db.close(); db = null;
    demand(await tree('/sources/vault') === beforeVault && await tree('/sources/livesync') === beforeSync);
    console.log(JSON.stringify({podUID: process.env.POD_UID, sameWorker: true, sourceMountsReadOnly: true,
      ramOnlyPouchDB: true, currentCredentialsMatchSettings: true, queueEmpty: true,
      localRemoteRevisionInventoriesMatch: true, remoteStable: true, ...revisions,
      visibleNotes: notes.length, physicalPathsSizesAndContentMatch: true, mtimeOnlyDriftCount, conflictsAbsent: true,
      noteContentInventorySHA256: createHash('sha256').update(JSON.stringify(noteHashes.sort(([a], [b]) => a.localeCompare(b)))).digest('hex'),
      vaultTreeSHA256: beforeVault, syncTreeSHA256: beforeSync,
      sourceTreesUnchanged: true, replicationStarted: false, applicationStarted: false}));
  } finally {
    if (db) await db.close();
    await fs.rm('/workspace/private/sync', {recursive: true, force: true});
    await fs.rmdir('/workspace/private');
  }
}
if (process.argv[1] && import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href) {
  main().catch(() => { console.error('SYNC_RECONCILIATION_REFUSED stage=' + stage); process.exit(1); });
}
