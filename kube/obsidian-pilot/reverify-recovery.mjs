// Read-only retained-artifact check. Never opens original Cortex state or starts apps.
import * as fs from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {createRequire} from 'node:module';
import {verifyArchive} from './backup-archive.mjs';

const generation = 'backup-1794071361726-974ddee9-2495-4e99-97f0-2d7603df928d';
const expected = {vault: 'obsidian-pilot', transactionID: 'crash-recovery-55282197-7765-4269-906f-c34124d350f7',
  captureKind: 'crash-recovery'};
const inventory = '75a10e47166df98f38e8070b2af21ca0cdffe9b4c6fea2af054d443f1f360f9c';
function demand(value) { if (!value) throw new Error('RECOVERY_REVERIFY_REFUSED'); }
async function main() {
  process.umask(0o077);
  demand(process.getuid() === 1000 && process.env.NODE_NAME === 'bletchley002');
  const mountinfo = await fs.readFile('/proc/self/mountinfo', 'utf8');
  const mount = mountinfo.split('\n').filter(line => line.split(' ')[4] === '/backups');
  demand(mount.length === 1 && mount[0].split(' ')[5].split(',').includes('ro'));
  const details = mount[0].split(' - ')[1].split(' ');
  demand(['nfs', 'nfs4'].includes(details[0]) && details[1] ===
    'lynott:/volume1/kubedata1/obsidian-pilot-recovery-captures-pvc-3d064d65-9769-4344-b5f7-52d84bb865e0');
  demand(mountinfo.split('\n').some(line => line.split(' ')[4] === '/workspace' && line.includes(' - tmpfs ')));
  demand((await fs.readFile('/proc/swaps', 'utf8')).trim().split('\n').length === 1);
  const key = await fs.readFile('/key/key.bin');
  demand(key.length === 32);
  const archive = `/backups/recovery/${generation}/bundle.enc`;
  const before = createHash('sha256').update(await fs.readFile(archive)).digest('hex');
  await fs.mkdir('/workspace/private', {mode: 0o700});
  const result = await verifyArchive(archive, key, expected, '/workspace/private/restored');
  demand(result.files === 131 && result.bytes === 4547349 && result.inventorySHA256 === inventory);
  key.fill(0);
  // Resolve the exact image's native SQLite binding, not host SQLite or a new install.
  const require = createRequire(process.cwd() + '/package.json');
  const Database = require('better-sqlite3');
  const databases = [];
  for (const name of ['index', 'oauth']) {
    const db = new Database(`/workspace/private/restored/cortex/${name}.db`, {fileMustExist: true});
    try {
      demand(db.pragma('integrity_check').every(row => Object.values(row)[0] === 'ok'));
      demand(db.pragma('foreign_key_check').length === 0);
      const version = db.prepare('SELECT sqlite_version() AS version').get().version;
      demand(version === '3.53.4');
      const evidence = {database: name, sqliteVersion: version, integrityOK: true, foreignKeysOK: true};
      if (name === 'oauth') {
        evidence.persistedAuthorizationRows = {};
        for (const table of ['clients', 'refresh_tokens', 'revoked_tokens', 'consumed_refresh_tokens', 'revoked_clients']) {
          evidence.persistedAuthorizationRows[table] = db.prepare(`SELECT count(*) AS n FROM ${table}`).get().n;
        }
      }
      databases.push(evidence);
    } finally { db.close(); }
  }
  demand(createHash('sha256').update(await fs.readFile(archive)).digest('hex') === before);
  // Only this fresh private tmpfs extraction, never retained or original state.
  await fs.rm('/workspace/private/restored', {recursive: true});
  await fs.rmdir('/workspace/private');
  console.log(JSON.stringify({artifactAuthenticated: true, files: result.files, bytes: result.bytes,
    inventorySHA256: result.inventorySHA256, artifactUnchanged: true, databases,
    plaintextRamCopiesRemoved: true, originalCortexMounted: false, applicationStarted: false,
    restartAuthorizedByThisCheck: false}));
}
main().catch(() => { console.error('RECOVERY_REVERIFY_REFUSED'); process.exit(1); });
