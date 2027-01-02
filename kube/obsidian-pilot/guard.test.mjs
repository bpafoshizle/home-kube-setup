import assert from 'node:assert/strict';
import test from 'node:test';
import * as fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';
import { DatabaseSync } from 'node:sqlite';
import { boundedCheck, checkCapacity, diagnosticCode, parseMounts, verify } from './chart/files/guard.mjs';

const healthy = { blocks: 1000n, bavail: 500n, bsize: 1048576n, files: 1000n, ffree: 500n };
test('filesystem failures have fixed diagnostics without paths or contents', () => {
  assert.equal(diagnosticCode(Object.assign(new Error('private-path-or-token'), {code: 'EIO'})), 'STORAGE_IO_ERROR');
  assert.equal(diagnosticCode(Object.assign(new Error('private-path'), {code: 'ENOENT'})), 'STATE_PATH_MISSING');
});
test('JSON errors and known guard codes never print raw exceptions', () => {
  assert.equal(diagnosticCode(new SyntaxError('private JSON fragment')), 'STATE_JSON_INVALID');
  assert.equal(diagnosticCode(new Error('OWNER_NOT_RELEASED')), 'OWNER_NOT_RELEASED');
});
test('unknown uppercase and arbitrary errors are not treated as safe logs', () => {
  assert.equal(diagnosticCode(new Error('PRIVATE_TOKEN_TEXT')), 'CHECK_FAILED');
  assert.equal(diagnosticCode({code: 'private credential', message: 'private note'}), 'CHECK_FAILED');
  assert.equal(diagnosticCode(null), 'CHECK_FAILED');
});
function fixture(overrides = {}) {
  const files = {
    '/release/release.json': JSON.stringify({ vault: 'pilot', node: 'worker', podUID: 'pod-one' }),
    '/proc/self/mountinfo': '12 1 8:0 / /data rw - ext4 /dev/sda rw\n',
    '/data/.pilot-storage.json': JSON.stringify({ vault: 'pilot', lun_uuid: 'expected-lun' }),
    ...overrides,
  };
  const config = { vault: 'pilot', node: 'worker', podUID: 'pod-one', releaseFile: '/release/release.json',
    mounts: [{ path: '/data', types: ['ext4'], source: '/dev/sda', marker: '.pilot-storage.json',
      identity: { vault: 'pilot', lun_uuid: 'expected-lun' }, required: [{ path: 'index.db' }] }] };
  const dependencies = {
    async readFile(path) { if (!(path in files)) throw new Error('missing'); return files[path]; },
    async lstat() { return { isFile: () => true, isSymbolicLink: () => false, size: 100 }; },
    async statfs() { return healthy; },
  };
  return { config, dependencies };
}

test('mountinfo decodes escaped paths', () => {
  assert.equal(parseMounts('12 1 8:0 / /some\\040path rw - ext4 /dev/sda rw')[0].path, '/some path');
});
test('expected mount, identity, state, release and capacity pass', async () => {
  const { config, dependencies } = fixture();
  assert.deepEqual(await verify(config, dependencies), { warning: false });
});
test('a new Pod cannot reuse a former Pod release', async () => {
  const { config, dependencies } = fixture();
  config.podUID = 'replacement';
  await assert.rejects(verify(config, dependencies), /OWNER_NOT_RELEASED/);
});
test('plain directory or wrong filesystem never falls back', async () => {
  for (const value of ['', '12 1 0:9 / /data rw - overlay overlay rw\n']) {
    const { config, dependencies } = fixture({ '/proc/self/mountinfo': value });
    await assert.rejects(verify(config, dependencies), /EXPECTED_MOUNT_ABSENT/);
  }
});
test('wrong storage source refuses even with a valid copied marker', async () => {
  const { config, dependencies } = fixture({ '/proc/self/mountinfo': '12 1 8:0 / /data rw - ext4 /dev/sdb rw\n' });
  await assert.rejects(verify(config, dependencies), /EXPECTED_MOUNT_ABSENT/);
});
test('dual block grant uses the attested device number for this owner, regardless of disk name', async () => {
  const release = {vault: 'pilot', node: 'worker', podUID: 'pod-one'};
  async function check(disk, device, grant, error) {
    const {config, dependencies} = fixture({
      '/proc/self/mountinfo': `12 1 ${device} / /data rw - ext4 ${disk} rw\n`,
      '/release/release.json': JSON.stringify(grant),
      '/data/.pilot-storage.json': '{"vault":"pilot","lun_uuid":"expected-lun","filesystem_uuid":"expected-fs"}',
    });
    delete config.mounts[0].source;
    config.mounts[0].blockRole = 'cortex';
    config.mounts[0].identity.filesystem_uuid = 'expected-fs';
    if (error) await assert.rejects(verify(config, dependencies), error);
    else await verify(config, dependencies);
  }
  await check('/dev/sda', '8:0', {...release, blockDevices: {cortex: '8:0', sync: '8:16'}});
  await check('/dev/sdb', '8:16', {...release, blockDevices: {cortex: '8:16', sync: '8:0'}});
  await check('/dev/sda', '8:0', {...release, blockDevices: {cortex: '8:16', sync: '8:0'}}, /EXPECTED_MOUNT_ABSENT/);
  await check('/dev/sdb', '8:16', release, /OWNER_NOT_RELEASED/);
});
test('NFS subPath identity requires its observed full source, not the PVC root', async () => {
  const {config, dependencies} = fixture({'/proc/self/mountinfo':
    '12 1 0:9 / /data rw - nfs4 lynott:/pilot/state rw\n'});
  config.mounts[0].types = ['nfs', 'nfs4'];
  config.mounts[0].source = 'lynott:/pilot/state';
  assert.deepEqual(await verify(config, dependencies), {warning: false});
  config.mounts[0].source = 'lynott:/pilot';
  await assert.rejects(verify(config, dependencies), /EXPECTED_MOUNT_ABSENT/);
});
test('wrong sentinel refuses', async () => {
  const { config, dependencies } = fixture({ '/data/.pilot-storage.json': '{"vault":"different"}' });
  await assert.rejects(verify(config, dependencies), /STORAGE_IDENTITY_MISMATCH/);
});
test('missing application state refuses instead of recreating it', async () => {
  const { config, dependencies } = fixture();
  dependencies.lstat = async path => { if (path.endsWith('index.db')) throw new Error('absent');
    return { isFile: () => true, isSymbolicLink: () => false }; };
  await assert.rejects(verify(config, dependencies), /absent/);
});
test('symlink sentinel refuses', async () => {
  const { config, dependencies } = fixture();
  dependencies.lstat = async () => ({ isFile: () => true, isSymbolicLink: () => true });
  await assert.rejects(verify(config, dependencies), /IDENTITY_MARKER_INVALID/);
});
test('capacity warning and critical stop are distinct', () => {
  assert.equal(checkCapacity({ ...healthy, bavail: 190n }, {}), true);
  assert.throws(() => checkCapacity({ ...healthy, bavail: 100n }, {}), /CAPACITY_CRITICAL/);
  assert.throws(() => checkCapacity({ ...healthy, ffree: 90n }, {}), /INODES_CRITICAL/);
});
test('hung storage operation fails within bounded time', async () => {
  await assert.rejects(boundedCheck(() => new Promise(() => {}), 10), /STORAGE_CHECK_TIMEOUT/);
});
test('projected ConfigMap symlink cannot silently skip the startup guard', async () => {
  const directory = await fs.mkdtemp(path.join(os.tmpdir(), 'pilot-guard-entrypoint-'));
  const link = path.join(directory, 'guard.mjs');
  try {
    await fs.symlink(fileURLToPath(new URL('./chart/files/guard.mjs', import.meta.url)), link);
    const result = spawnSync(process.execPath, [link], {encoding: 'utf8', timeout: 10000});
    assert.equal(result.status, 1);
    assert.match(result.stderr, /PILOT_GUARD_START_REFUSED/);
  } finally {
    await fs.unlink(link);
    await fs.rmdir(directory);
  }
});

function snapshotFixture(seen, exists) {
  const original = fixture();
  original.config.observedFiles = {stateFile: '/data/.guard-observed-files.json', paths: ['/data/snapshot.json']};
  const read = original.dependencies.readFile;
  original.dependencies.readFile = async path => path === '/data/.guard-observed-files.json' ?
    JSON.stringify({version: 1, vault: 'pilot', observed: {'/data/snapshot.json': seen}}) :
    path === '/data/snapshot.json' && exists ? '[]' : read(path);
  const stat = original.dependencies.lstat;
  original.dependencies.lstat = async path => {
    if (path === '/data/snapshot.json' && !exists) throw Object.assign(new Error('missing snapshot'), {code: 'ENOENT'});
    return stat(path);
  };
  return original;
}
test('never-created optional queue snapshot may be absent only with initialized checkpoint', async () => {
  const {config, dependencies} = snapshotFixture(false, false);
  assert.deepEqual(await verify(config, dependencies), {warning: false});
});
test('previously observed queue snapshot cannot disappear', async () => {
  const {config, dependencies} = snapshotFixture(true, false);
  await assert.rejects(verify(config, dependencies), /missing snapshot/);
});
test('new queue snapshot is durably marked required before continuing', async () => {
  const {config, dependencies} = snapshotFixture(false, true);
  let saved;
  dependencies.persistObservedState = async (path, state) => { saved = state; };
  await verify(config, dependencies);
  assert.equal(saved.observed['/data/snapshot.json'], true);
});
test('missing observation checkpoint is never recreated automatically', async () => {
  const {config, dependencies} = snapshotFixture(false, false);
  const read = dependencies.readFile;
  dependencies.readFile = async path => {
    if (path === '/data/.guard-observed-files.json') throw new Error('checkpoint missing');
    return read(path);
  };
  await assert.rejects(verify(config, dependencies), /checkpoint missing/);
});
test('malformed required JSON state is refused, not initialized to defaults', async () => {
  const {config, dependencies} = fixture();
  config.mounts[0].required = [{path: 'settings.json', format: 'json'}];
  const read = dependencies.readFile;
  dependencies.readFile = async path => path === '/data/settings.json' ? '{broken' : read(path);
  await assert.rejects(verify(config, dependencies), SyntaxError);
});
test('well-formed settings for the wrong database are refused', async () => {
  const {config, dependencies} = fixture();
  config.mounts[0].required = [{path: 'settings.json', format: 'json', identity: {database: 'pilot'}}];
  const read = dependencies.readFile;
  dependencies.readFile = async path => path === '/data/settings.json' ? '{"database":"other"}' : read(path);
  await assert.rejects(verify(config, dependencies), /REQUIRED_STATE_IDENTITY_MISMATCH/);
});

// Paths independently observed from the pinned ARM64 image after fresh rebuild,
// watched edit and clean stop with state at /data and the vault at /vault.
const runtime = '/data/.livesync/runtime';
const scope = `${runtime}/scopes/ab00a299274e386d34486c306a4f855a0bdc607d5c4eb256ded45f6fe596779b` +
  '/27d33c883a0ee639bfd4331c771837a43407083ac5172d8aeefd14a0a48a9ca5';
const kv = `${scope}/keyvalue-db.json`;
const queue = `${scope}/storage-events.json`;
const device = `${runtime}/local-storage.json`;
const level = '/data/headless-vault-headless-app-livesync-v2';
const settingsPath = '/data/.livesync/settings.json';
const initializedPath = '/data/.pilot-sync-initialized.json';

function scopedFixture() {
  const {config, dependencies} = fixture();
  config.mounts[0].required = [];
  config.mounts.push({path: '/vault', types: ['nfs4'], source: 'nas:/synthetic/vault',
    marker: '.pilot-vault.json', identity: {vault: 'pilot'}});
  config.scopedLiveSync = {layout: '1.0.52', database: 'synthetic-db',
    uri: 'http://synthetic-db:5984', user: 'synthetic-user'};
  const settings = {couchDB_URI: 'http://synthetic-db:5984', couchDB_USER: 'synthetic-user',
    couchDB_DBNAME: 'synthetic-db', additionalSuffixOfDatabaseName: 'headless-app',
    isConfigured: true, encrypt: true, liveSync: true, resolveConflictsByNewerFile: false,
    useIndexedDBAdapter: false};
  const initialized = {vault: 'pilot', initialized: true, layout: '1.0.52',
    vaultPath: '/vault', database: 'synthetic-db', databaseName: 'headless-vault-headless-app'};
  const files = new Map(Object.entries({
    '/proc/self/mountinfo': '12 1 8:0 / /data rw - ext4 /dev/sda rw\n' +
      '13 1 0:9 / /vault rw - nfs4 nas:/synthetic/vault rw\n',
    '/vault/.pilot-vault.json': '{"vault":"pilot"}',
    '/data/.pilot-storage.json': '{"vault":"pilot","lun_uuid":"expected-lun"}',
    '/release/release.json': '{"vault":"pilot","node":"worker","podUID":"pod-one"}',
    [settingsPath]: JSON.stringify(settings),
    [initializedPath]: JSON.stringify(initialized),
    [kv]: '{"cli-legacy-state-reviewed":true}',
    [queue]: '[]',
    [device]: '{"name":"synthetic"}',
    [`${level}/CURRENT`]: 'MANIFEST-000001\n',
    [`${level}/MANIFEST-000001`]: 'nonempty',
  }));
  const reads = [];
  const links = new Set();
  const missing = () => Object.assign(new Error('private test path absent'), {code: 'ENOENT'});
  dependencies.readFile = async path => {
    reads.push(path);
    if (!files.has(path)) throw missing();
    return files.get(path);
  };
  dependencies.lstat = async path => {
    const exists = files.has(path);
    const directory = !exists && [...files.keys()].some(value => value.startsWith(path + '/'));
    if (!exists && !directory && !links.has(path)) throw missing();
    return {isFile: () => exists, isDirectory: () => directory,
      isSymbolicLink: () => links.has(path), size: files.get(path)?.length, mode: 0o600};
  };
  return {config, dependencies, files, reads, links, settings, initialized};
}

test('1.0.52 validates the exact active files without reading retained legacy artifacts', async () => {
  const {config, dependencies, files, reads} = scopedFixture();
  const legacy = [`${runtime}/keyvalue-db.json`, '/vault/.livesync-snapshot.json'];
  for (const path of legacy) files.set(path, '');
  assert.deepEqual(await verify(config, dependencies), {warning: false});
  assert.ok([kv, queue, device].every(path => reads.includes(path)));
  assert.ok(legacy.every(path => !reads.includes(path)));
  files.set(queue, '[{"type":"CHANGED","args":{"file":{"path":"synthetic.md"}}},{"type":"SENTINEL_FLUSH"}]');
  assert.deepEqual(await verify(config, dependencies), {warning: false});
});

test('1.0.58 requires ext4 and structurally valid scoped SQLite WAL state', async t => {
  const {config, dependencies, files, initialized} = scopedFixture();
  const sqlite = `${scope}/keyvalue-db.sqlite`;
  const scratch = await fs.mkdtemp(path.join(os.tmpdir(), 'pilot-wal-'));
  t.after(() => fs.rm(scratch, {recursive: true, force: true}));
  const dbPath = path.join(scratch, 'db.sqlite');
  const db = new DatabaseSync(dbPath);
  try {
    db.exec('PRAGMA journal_mode=WAL; CREATE TABLE fixture (value TEXT);');
  } finally {
    db.close();
  }
  const contents = await fs.readFile(dbPath);
  files.delete(kv);
  files.set(sqlite, contents);
  config.scopedLiveSync.layout = '1.0.58';
  files.set(initializedPath, JSON.stringify({...initialized, layout: '1.0.58'}));
  config.mounts[0].identity.filesystem_uuid = 'expected-fs';
  files.set('/data/.pilot-storage.json', '{"vault":"pilot","lun_uuid":"expected-lun","filesystem_uuid":"expected-fs"}');
  dependencies.open = async file => {
    assert.equal(file, sqlite);
    return {
      async read(buffer) { return {bytesRead: files.get(sqlite).copy(buffer)}; },
      async close() {},
    };
  };
  assert.deepEqual(await verify(config, dependencies), {warning: false});
  files.set(sqlite, contents.subarray(0, 100));
  await assert.rejects(verify(config, dependencies), /REQUIRED_STATE_SHAPE_INVALID/);
  files.set(sqlite, contents.subarray(0, contents.length - 1));
  await assert.rejects(verify(config, dependencies), /REQUIRED_STATE_SHAPE_INVALID/);
  files.set(sqlite, contents);
  contents[18] = 1;
  await assert.rejects(verify(config, dependencies), /REQUIRED_STATE_SHAPE_INVALID/);
  contents[18] = 2;
  files.set(kv, '{}');
  await assert.rejects(verify(config, dependencies), /LIVESYNC_RECONSTRUCTION_PRESENT/);
  files.delete(kv);
  config.mounts[0].types.push('nfs4');
  await assert.rejects(verify(config, dependencies), /STATE_CONFIG_INVALID/);
  config.mounts[0].types = ['ext4'];
  files.delete(sqlite);
  await assert.rejects(verify(config, dependencies), {code: 'ENOENT'});
});

test('missing active state fails even with legacy, wrong-vault and wrong-database copies', async () => {
  for (const missing of [settingsPath, initializedPath, kv, queue, device, `${level}/CURRENT`,
    `${level}/MANIFEST-000001`]) {
    const {config, dependencies, files} = scopedFixture();
    files.set(`${runtime}/keyvalue-db.json`, '{}');
    files.set('/vault/.livesync-snapshot.json', '[]');
    files.set(`${path.dirname(scope)}/other-vault/${path.basename(missing)}`, '{}');
    files.set(`${runtime}/scopes/other-database/${path.basename(scope)}/${path.basename(missing)}`, '{}');
    files.set('/data/headless-vault-livesync-v2/CURRENT', 'MANIFEST-000001\n');
    files.set('/data/headless-vault-livesync-v2/MANIFEST-000001', 'nonempty');
    files.delete(missing);
    await assert.rejects(verify(config, dependencies), {code: 'ENOENT'});
  }
});

test('LevelDB can replace CURRENT and retire the old manifest while the guard checks it', async () => {
  const {config, dependencies, files} = scopedFixture();
  const lstat = dependencies.lstat;
  dependencies.lstat = async path => {
    if (path === `${level}/MANIFEST-000001`) {
      files.set(`${level}/MANIFEST-000002`, 'replacement manifest');
      files.set(`${level}/CURRENT`, 'MANIFEST-000002\n');
      files.delete(path);
    }
    return lstat(path);
  };
  assert.deepEqual(await verify(config, dependencies), {warning: false});
});

test('malformed active JSON and wrong JSON types fail closed', async () => {
  for (const [path, contents, reason] of [
    [kv, '', 'STATE_JSON_INVALID'], [queue, '{', 'STATE_JSON_INVALID'],
    [device, '{', 'STATE_JSON_INVALID'], [kv, 'null', 'REQUIRED_STATE_SHAPE_INVALID'],
    [kv, '[]', 'REQUIRED_STATE_SHAPE_INVALID'], [queue, '{}', 'REQUIRED_STATE_SHAPE_INVALID'],
    [queue, '[null]', 'REQUIRED_STATE_SHAPE_INVALID'], [queue, '[{"type":"CHANGED"}]', 'REQUIRED_STATE_SHAPE_INVALID'],
    [device, '{"key":42}', 'REQUIRED_STATE_SHAPE_INVALID'],
    [`${level}/CURRENT`, '../outside\n', 'REQUIRED_STATE_SHAPE_INVALID'],
  ]) {
    const {config, dependencies, files} = scopedFixture();
    files.set(path, contents);
    await assert.rejects(verify(config, dependencies), error => diagnosticCode(error) === reason);
  }
});

test('wrong remote settings, database selection or bootstrap identity are refused', async () => {
  for (const overrides of [{couchDB_DBNAME: 'other'}, {couchDB_URI: 'http://other:5984'},
    {couchDB_USER: 'other'}, {additionalSuffixOfDatabaseName: 'other'}]) {
    const {config, dependencies, files, settings} = scopedFixture();
    files.set(settingsPath, JSON.stringify({...settings, ...overrides}));
    await assert.rejects(verify(config, dependencies), /REQUIRED_STATE_IDENTITY_MISMATCH/);
  }
  for (const marker of [{vault: 'pilot', initialized: true}, {vaultPath: '/another/vault'}]) {
    const {config, dependencies, files, initialized} = scopedFixture();
    files.set(initializedPath, JSON.stringify(marker.initialized ? marker : {...initialized, ...marker}));
    await assert.rejects(verify(config, dependencies), /REQUIRED_STATE_IDENTITY_MISMATCH/);
  }
});

test('symlinked active files or directories and unfinished reconstruction are never followed', async () => {
  for (const link of [kv, scope, `${runtime}/scopes`, '/data/.livesync', level]) {
    const {config, dependencies, links} = scopedFixture();
    links.add(link);
    await assert.rejects(verify(config, dependencies), /REQUIRED_STATE_ABSENT/);
  }
  const {config, dependencies, links} = scopedFixture();
  links.add('/data/.livesync/reconstruction.json');
  await assert.rejects(verify(config, dependencies), /LIVESYNC_RECONSTRUCTION_PRESENT/);
});
