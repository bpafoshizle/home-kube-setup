// Exceptional original-state journal/WAL recovery only; NEVER starts either app.
import * as fs from 'node:fs/promises';
import {constants} from 'node:fs';
import {createHash} from 'node:crypto';
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import {realpathSync} from 'node:fs';
import {verifyArchive} from './backup-archive.mjs';

const authTables = ['clients', 'refresh_tokens', 'revoked_tokens', 'consumed_refresh_tokens', 'revoked_clients'];
function demand(value) { if (!value) throw new Error('ORIGINAL_RECOVERY_REFUSED'); }
export function checkProof(plan, proof, env, now) {
  demand(proof.approved === true && proof.podUID === env.POD_UID && proof.node === env.NODE_NAME &&
    plan.podUID === env.POD_UID && plan.node === 'bletchley002' && env.NODE_NAME === plan.node &&
    proof.transactionID === plan.transactionID && proof.lunUUID === '9a583351-01a2-45f5-abed-b38a476594dd' &&
    proof.filesystemUUID === '256f8624-4e9c-45eb-95de-9103c3c955fe' &&
    proof.exactMountedIdentity === true && proof.otherWorkersIdle === true && proof.emptyLostFound === true &&
    Number.isFinite(Date.parse(proof.observedAt)) && Date.parse(proof.observedAt) <= now &&
    now - Date.parse(proof.observedAt) < 300000);
}
export function requireEmptyAuthorization(db) {
  for (const table of authTables) demand(db.prepare(`SELECT count(*) AS n FROM ${table}`).get().n === 0);
}
export function checkDatabase(db) {
  demand(db.prepare('SELECT sqlite_version() AS version').get().version === '3.53.4');
  const integrity = db.pragma('integrity_check');
  demand(integrity.length === 1 && Object.values(integrity[0])[0] === 'ok');
  demand(db.pragma('foreign_key_check').length === 0);
}
export function requireCheckpoint(result) {
  demand(result.length === 1 && result[0].busy === 0 && result[0].log === 0 && result[0].checkpointed === 0);
}
async function tree(root, skipLostFound = false) {
  const hash = createHash('sha256');
  let files = 0, bytes = 0;
  async function walk(relative) {
    if (skipLostFound && relative === 'lost+found') return; // independently proven empty on BOTH roots
    const path = relative ? root + '/' + relative : root;
    const info = await fs.lstat(path);
    demand(info.isDirectory() || (info.isFile() && info.nlink === 1));
    hash.update(JSON.stringify([relative, info.isDirectory() ? 'directory' : 'file', info.mode & 0o777,
      info.isFile() ? info.size : 0]));
    if (info.isDirectory()) {
      for (const name of (await fs.readdir(path)).sort()) await walk(relative ? relative + '/' + name : name);
    } else {
      demand(info.size <= 128 * 1024 * 1024 && bytes + info.size <= 128 * 1024 * 1024);
      const fd = await fs.open(path, constants.O_RDONLY | constants.O_NOFOLLOW);
      try { hash.update(createHash('sha256').update(await fd.readFile()).digest('hex')); }
      finally { await fd.close(); }
      files++; bytes += info.size;
    }
  }
  await walk('');
  return {sha256: hash.digest('hex'), files, bytes};
}
async function json(path) { return JSON.parse(await fs.readFile(path, 'utf8')); }
let stage = 'wait-exact-mounted-proof';
async function main() {
  process.umask(0o077);
  demand(process.getuid() === 1000 && process.env.POD_UID);
  let plan, proof;
  const deadline = Date.now() + 240000;
  while (Date.now() < deadline) {
    plan = await json('/plan/plan.json'); proof = await json('/plan/mount-proof.json');
    if (proof.approved === true) break;
    await new Promise(resolve => setTimeout(resolve, 1000));
  }
  checkProof(plan, proof, process.env, Date.now());
  demand(plan.applicationRestart === false && plan.originalStateRecovery === true);
  const mountinfo = await fs.readFile('/proc/self/mountinfo', 'utf8');
  for (const [location, source, types, readonly] of [
    ['/sources/cortex', proof.device, ['ext4'], false],
    ['/sources/vault', plan.vaultSource, ['nfs', 'nfs4'], true],
    ['/sources/livesync', plan.syncSource, ['nfs', 'nfs4'], true],
    ['/backups', plan.backupSource, ['nfs', 'nfs4'], true],
    ['/workspace', 'tmpfs', ['tmpfs'], false]]) {
    const matches = mountinfo.split('\n').filter(line => line.split(' ')[4] === location);
    demand(matches.length === 1);
    const [left, right] = matches[0].split(' - '), fields = right.split(' ');
    demand(types.includes(fields[0]) && fields[1] === source &&
      left.split(' ')[5].split(',').includes(readonly ? 'ro' : 'rw'));
    if (location === '/sources/cortex') demand(!fields[2].split(',').some(v => ['noload', 'norecovery'].includes(v)));
  }
  demand((await fs.readFile('/proc/swaps', 'utf8')).trim().split('\n').length === 1);
  stage = 'authenticate-retained-capture';
  await fs.mkdir('/workspace/private', {mode: 0o700});
  const key = await fs.readFile('/key/key.bin');
  try {
    const result = await verifyArchive('/backups/recovery/' + plan.generation + '/bundle.enc', key,
      {vault: 'obsidian-pilot', transactionID: plan.captureTransactionID, captureKind: 'crash-recovery'},
      '/workspace/private/restored');
    demand(result.inventorySHA256 === plan.inventorySHA256 && result.files === 131 && result.bytes === 4547349);
    stage = 'compare-original-logical-state-after-journal-replay';
    demand((await fs.readdir('/workspace/private/restored/cortex/lost+found')).length === 0);
    for (const root of ['vault', 'livesync', 'cortex']) {
      demand(JSON.stringify(await tree('/sources/' + root, root === 'cortex')) ===
        JSON.stringify(await tree('/workspace/private/restored/' + root, root === 'cortex')));
    }
    const beforeSync = await tree('/sources/livesync'), beforeVault = await tree('/sources/vault');
    stage = 'recover-original-sqlite-wal';
    const require = createRequire(process.cwd() + '/package.json');
    const Database = require('better-sqlite3');
    const evidence = [];
    // No create/migration/reset: exact existing files and schema only.
    for (const name of ['oauth', 'index']) {
      const path = `/sources/cortex/${name}.db`;
      demand((await fs.stat(path)).size > 0);
      let db = new Database(path, {fileMustExist: true});
      try {
        checkDatabase(db);
        if (name === 'oauth') requireEmptyAuthorization(db);
        demand(db.pragma('journal_mode', {simple: true}) === 'wal');
        requireCheckpoint(db.pragma('wal_checkpoint(TRUNCATE)'));
      } finally { db.close(); }
      db = new Database(path, {fileMustExist: true});
      try { checkDatabase(db); if (name === 'oauth') requireEmptyAuthorization(db); }
      finally { db.close(); }
      const fd = await fs.open(path, 'r');
      try { await fd.sync(); } finally { await fd.close(); }
      evidence.push({database: name, sqliteVersion: '3.53.4', integrityOK: true, foreignKeysOK: true,
        walCheckpointCompleted: true, reopenedOK: true});
    }
    const directory = await fs.open('/sources/cortex', 'r');
    try { await directory.sync(); } finally { await directory.close(); }
    demand(JSON.stringify(await tree('/sources/livesync')) === JSON.stringify(beforeSync) &&
      JSON.stringify(await tree('/sources/vault')) === JSON.stringify(beforeVault));
    console.log(JSON.stringify({transactionID: plan.transactionID, podUID: process.env.POD_UID,
      originalLogicalStateMatchedCaptureAfterMount: true, originalDatabases: evidence,
      persistedAuthorizationEmpty: true, vaultAndSyncUnchanged: true, applicationStarted: false,
      automaticRestorePerformed: false, filesystemRepairCommandRun: false, cleanStopProofForFailedOwner: false}));
  } finally {
    key.fill(0);
    await fs.rm('/workspace/private/restored', {recursive: true, force: true});
    await fs.rmdir('/workspace/private');
  }
}
if (process.argv[1] && import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href) {
  main().catch(() => { console.error('ORIGINAL_RECOVERY_REFUSED stage=' + stage); process.exit(1); });
}
