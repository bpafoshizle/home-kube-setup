// Canonical fail-closed process wrapper shared by the two pinned Node images.
// This is NOT fencing: every new Pod must also be operator-released BEFORE
// scheduling/mounting. An unreachable former worker must be physically fenced.
import * as fs from 'node:fs/promises';
import { constants, realpathSync } from 'node:fs';
import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { pathToFileURL } from 'node:url';

function requireCondition(value, code) {
  if (!value) throw new Error(code);
}

export function diagnosticCode(error) {
  // Explicit vocabulary only: an arbitrary uppercase error message can still be
  // a credential/content fragment, so never infer safety from its character set.
  const filesystem = {EIO: 'STORAGE_IO_ERROR', EACCES: 'STATE_ACCESS_DENIED',
    ENOENT: 'STATE_PATH_MISSING', ENOSPC: 'STORAGE_FULL', EROFS: 'STORAGE_READ_ONLY'};
  if (Object.hasOwn(filesystem, error?.code)) return filesystem[error.code];
  if (error instanceof SyntaxError) return 'STATE_JSON_INVALID';
  const known = new Set(['MOUNTINFO_INVALID', 'CAPACITY_UNKNOWN', 'CAPACITY_POLICY_INVALID',
    'CAPACITY_CRITICAL', 'INODES_CRITICAL', 'OBSERVED_POLICY_INVALID', 'OBSERVED_STATE_INVALID',
    'OBSERVED_FILE_INVALID', 'CONFIG_INVALID', 'OWNER_NOT_RELEASED', 'MOUNT_CONFIG_INVALID',
    'EXPECTED_MOUNT_ABSENT', 'MARKER_CONFIG_INVALID', 'IDENTITY_MARKER_INVALID',
    'STORAGE_IDENTITY_MISMATCH', 'STATE_CONFIG_INVALID', 'REQUIRED_STATE_ABSENT',
    'PRIVATE_STATE_PERMISSIONS_INVALID', 'REQUIRED_STATE_IDENTITY_MISMATCH',
    'REQUIRED_STATE_SHAPE_INVALID', 'LIVESYNC_RECONSTRUCTION_PRESENT',
    'STORAGE_CHECK_TIMEOUT', 'INVOCATION_INVALID']);
  return known.has(error?.message) ? error.message : 'CHECK_FAILED';
}

function unescapeMount(value) {
  return value.replace(/\\([0-7]{3})/g, (_, octal) => String.fromCharCode(parseInt(octal, 8)));
}

async function readJsonStable(io, path) {
  // Upstream JSON writers are not all atomic; tolerate a short in-progress write,
  // but never turn a persistently malformed state file into empty/default state.
  for (let attempt = 0; ; attempt++) {
    try { return JSON.parse(await io.readFile(path, 'utf8')); } catch (error) {
      if (!(error instanceof SyntaxError) || attempt >= 5) throw error;
      await new Promise(resolve => setTimeout(resolve, 25));
    }
  }
}

export function parseMounts(text) {
  return text.trim().split('\n').filter(Boolean).map(line => {
    const [before, after] = line.split(' - ');
    requireCondition(before && after, 'MOUNTINFO_INVALID');
    const left = before.split(' ');
    const right = after.split(' ');
    return { path: unescapeMount(left[4]), type: right[0], source: unescapeMount(right[1]), device: left[2] };
  });
}

export function checkCapacity(stats, policy) {
  const blocks = BigInt(stats.blocks);
  const available = BigInt(stats.bavail);
  const freeBytes = available * BigInt(stats.bsize);
  requireCondition(blocks > 0n, 'CAPACITY_UNKNOWN');
  const criticalPercent = BigInt(policy.criticalPercent ?? 10);
  const warningPercent = BigInt(policy.warningPercent ?? 20);
  requireCondition(criticalPercent > 0n && criticalPercent < warningPercent && warningPercent < 100n,
    'CAPACITY_POLICY_INVALID');
  requireCondition(freeBytes > BigInt(policy.minimumFreeBytes ?? 134217728) &&
    available * 100n > blocks * criticalPercent, 'CAPACITY_CRITICAL');
  const files = BigInt(stats.files);
  const freeFiles = BigInt(stats.ffree);
  if (files > 0n) requireCondition(freeFiles * 100n > files * criticalPercent, 'INODES_CRITICAL');
  return available * 100n <= blocks * warningPercent ||
    (files > 0n && freeFiles * 100n <= files * warningPercent);
}

async function verifyObservedFiles(config, io) {
  const policy = config.observedFiles;
  if (!policy) return;
  requireCondition(policy.stateFile === '/data/.guard-observed-files.json' &&
    Array.isArray(policy.paths) && policy.paths.length > 0, 'OBSERVED_POLICY_INVALID');
  const info = await io.lstat(policy.stateFile);
  requireCondition(info.isFile() && !info.isSymbolicLink(), 'OBSERVED_STATE_INVALID');
  const state = JSON.parse(await io.readFile(policy.stateFile, 'utf8'));
  requireCondition(state.vault === config.vault && state.version === 1 && state.observed &&
    JSON.stringify(Object.keys(state.observed).sort()) === JSON.stringify([...policy.paths].sort()), 'OBSERVED_STATE_INVALID');
  let changed = false;
  for (const path of policy.paths) {
    requireCondition(typeof state.observed[path] === 'boolean' && !path.split('/').includes('..') &&
      config.mounts.some(mount => path.startsWith(mount.path + '/')), 'OBSERVED_POLICY_INVALID');
    try {
      const file = await io.lstat(path);
      requireCondition(file.isFile() && !file.isSymbolicLink(), 'OBSERVED_FILE_INVALID');
      requireCondition(Array.isArray(await readJsonStable(io, path)), 'OBSERVED_FILE_INVALID');
      if (!state.observed[path]) { state.observed[path] = true; changed = true; }
    } catch (error) {
      if (error.code !== 'ENOENT' || state.observed[path]) throw error;
    }
  }
  if (changed) {
    if (io.persistObservedState) {
      await io.persistObservedState(policy.stateFile, state);
    } else {
      // Bootstrap creates this checkpoint; normal startup never recreates it.
      // An interrupted update leaves a temporary file and fails closed on retry.
      const temporary = policy.stateFile + '.new';
      const file = await io.open(temporary, 'wx', 0o600);
      try { await file.writeFile(JSON.stringify(state)); await file.sync(); } finally { await file.close(); }
      await io.rename(temporary, policy.stateFile);
      const directory = await io.open('/data', 'r');
      try { await directory.sync(); } finally { await directory.close(); }
    }
  }
}

// Scoped LiveSync hashes the internal LevelDB vault name and the canonical
// vault mount path, NOT the remote CouchDB database name or the host/PVC path.
const livesyncDatabaseBase = 'headless-vault';
const livesyncVaultPath = '/vault';
const sha256 = value => createHash('sha256').update(value, 'utf8').digest('hex');

async function verifyScopedLiveSync(policy, config, io) {
  const root = '/data';
  requireCondition(['1.0.52', '1.0.58'].includes(policy?.layout) && config.observedFiles === undefined &&
    [root, livesyncVaultPath].every(path => config.mounts.some(mount => mount.path === path)) &&
    [policy.database, policy.uri, policy.user].every(value => typeof value === 'string' && value.length > 0),
    'STATE_CONFIG_INVALID');

  async function file(relative) {
    const components = relative.split('/');
    let path = root;
    for (const [i, component] of components.entries()) {
      path += '/' + component;
      const stat = await io.lstat(path);
      requireCondition(!stat.isSymbolicLink() && (i === components.length - 1 ?
        stat.isFile() : stat.isDirectory()), 'REQUIRED_STATE_ABSENT');
      if (i === components.length - 1) return {path, stat};
    }
  }
  async function json(relative, predicate, privateFile = false) {
    const {path, stat} = await file(relative);
    if (privateFile) requireCondition((stat.mode & 0o077) === 0, 'PRIVATE_STATE_PERMISSIONS_INVALID');
    const value = await readJsonStable(io, path);
    requireCondition(predicate(value), 'REQUIRED_STATE_SHAPE_INVALID');
    return value;
  }
  function record(value) { return value !== null && typeof value === 'object' && !Array.isArray(value); }
  function identity(actual, expected) {
    requireCondition(Object.entries(expected).every(([key, value]) => actual[key] === value),
      'REQUIRED_STATE_IDENTITY_MISMATCH');
  }

  const settings = await json('.livesync/settings.json', record, true);
  identity(settings, {
    couchDB_DBNAME: policy.database, couchDB_URI: policy.uri, couchDB_USER: policy.user,
    isConfigured: true, encrypt: true, liveSync: true, resolveConflictsByNewerFile: false,
    useIndexedDBAdapter: false,
  });
  // fetch/rebuild can persist a new local suffix (normally "headless-app").
  // An initial-state marker must attest the selection after reconstruction.
  const suffix = settings.additionalSuffixOfDatabaseName;
  requireCondition(typeof suffix === 'string' && /^[a-zA-Z0-9_-]{0,64}$/.test(suffix),
    'REQUIRED_STATE_SHAPE_INVALID');
  const databaseName = suffix ? `${livesyncDatabaseBase}-${suffix}` : livesyncDatabaseBase;
  identity(await json('.pilot-sync-initialized.json', record), {
    vault: config.vault, initialized: true, layout: policy.layout,
    database: policy.database, databaseName, vaultPath: livesyncVaultPath,
  });
  try {
    await io.lstat(`${root}/.livesync/reconstruction.json`);
    throw new Error('LIVESYNC_RECONSTRUCTION_PRESENT');
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
  }

  // Both active scoped files must already exist. Bootstrap must exercise the
  // watcher before stamping initialized state. No scan, import or fallback.
  const runtime = '.livesync/runtime';
  const scope = `${runtime}/scopes/${sha256(databaseName)}/${sha256(livesyncVaultPath)}`;
  if (policy.layout === '1.0.58') {
    const mount = config.mounts.find(entry => entry.path === root);
    requireCondition(mount.types.length === 1 && mount.types[0] === 'ext4' &&
      mount.identity.lun_uuid && mount.identity.filesystem_uuid, 'STATE_CONFIG_INVALID');
    try {
      await io.lstat(`${root}/${scope}/keyvalue-db.json`);
      throw new Error('LIVESYNC_RECONSTRUCTION_PRESENT');
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
    }
    const {path, stat} = await file(`${scope}/keyvalue-db.sqlite`);
    requireCondition(stat.size >= 512, 'REQUIRED_STATE_SHAPE_INVALID');
    const fd = await io.open(path, constants.O_RDONLY | constants.O_NOFOLLOW);
    try {
      const header = Buffer.alloc(101);
      const {bytesRead} = await fd.read(header, 0, header.length, 0);
      const encodedPageSize = header.readUInt16BE(16);
      const pageSize = encodedPageSize === 1 ? 65536 : encodedPageSize;
      requireCondition(bytesRead === header.length && header.subarray(0, 16).equals(Buffer.from('SQLite format 3\0')) &&
        pageSize >= 512 && pageSize <= 65536 && (pageSize & (pageSize - 1)) === 0 &&
        stat.size >= pageSize && stat.size % pageSize === 0 &&
        header[18] === 2 && header[19] === 2 &&
        header[21] === 64 && header[22] === 32 && header[23] === 32 && [5, 13].includes(header[100]),
        'REQUIRED_STATE_SHAPE_INVALID');
    } finally {
      await fd.close();
    }
  } else {
    await json(`${scope}/keyvalue-db.json`, record);
  }
  const eventTypes = ['CREATE', 'CHANGED', 'DELETE', 'RENAME', 'INTERNAL'];
  function storageEvent(entry) {
    if (!record(entry)) return false;
    if (entry.type === 'SENTINEL_FLUSH') return true;
    const filePath = entry.args?.file?.path;
    const oldPath = entry.args?.oldPath;
    return eventTypes.includes(entry.type) && typeof filePath === 'string' && filePath.length > 0 &&
      (entry.type !== 'RENAME' || (typeof oldPath === 'string' && oldPath.length > 0));
  }
  await json(`${scope}/storage-events.json`, value => Array.isArray(value) && value.every(storageEvent));
  // This device-level string map is deliberately unscoped in 1.0.52.
  await json(`${runtime}/local-storage.json`, value => record(value) &&
    Object.values(value).every(entry => typeof entry === 'string'));
  const level = `${databaseName}-livesync-v2`;
  const {path} = await file(`${level}/CURRENT`);
  let manifest = await io.readFile(path, 'utf8');
  for (let attempt = 0; ; attempt++) {
    requireCondition(/^MANIFEST-[0-9]+\n$/.test(manifest), 'REQUIRED_STATE_SHAPE_INVALID');
    try {
      requireCondition((await file(`${level}/${manifest.trimEnd()}`)).stat.size > 0, 'REQUIRED_STATE_ABSENT');
      break;
    } catch (error) {
      // LevelDB can replace CURRENT and retire the previous manifest between
      // these reads. Retry only on a demonstrated pointer change; a missing
      // manifest still referenced by CURRENT fails closed.
      if (error.code !== 'ENOENT' || attempt >= 3) throw error;
      const next = await io.readFile(path, 'utf8');
      if (next === manifest) throw error;
      manifest = next;
    }
  }
}

function exactRelease(config, release) {
  return release?.vault === config.vault && release.podUID === config.podUID && release.node === config.node;
}

function blockDevice(release, role) {
  const device = release?.blockDevices?.[role];
  return typeof device === 'string' && /^\d+:\d+$/.test(device) ? device : null;
}

export async function verify(config, dependencies = fs) {
  const { readFile, lstat, statfs } = dependencies;
  requireCondition(config.vault && config.podUID && config.node && config.releaseFile &&
    Array.isArray(config.mounts) && config.mounts.length > 0, 'CONFIG_INVALID');
  const release = JSON.parse(await readFile(config.releaseFile, 'utf8'));
  requireCondition(exactRelease(config, release), 'OWNER_NOT_RELEASED');
  const mounts = parseMounts(await readFile('/proc/self/mountinfo', 'utf8'));
  let warning = false;
  for (const expected of config.mounts) {
    const attested = expected.blockRole !== undefined;
    requireCondition(expected.path && expected.marker && expected.identity &&
      Array.isArray(expected.types) && expected.types.length > 0 &&
      (attested ? ['sync', 'cortex'].includes(expected.blockRole) && expected.types.length === 1 &&
        expected.types[0] === 'ext4' && expected.identity.lun_uuid && expected.identity.filesystem_uuid :
        typeof expected.source === 'string' && expected.source.length > 0), 'MOUNT_CONFIG_INVALID');
    const device = attested ? blockDevice(release, expected.blockRole) : null;
    requireCondition(!attested || device, 'OWNER_NOT_RELEASED');
    // Require an actual mount at this exact path, never a directory underneath
    // the image root. Reject stacked mount ambiguity instead of guessing.
    const actual = mounts.filter(mount => mount.path === expected.path);
    requireCondition(actual.length === 1 && expected.types.includes(actual[0].type) &&
      (attested ? actual[0].device === device : actual[0].source === expected.source), 'EXPECTED_MOUNT_ABSENT');
    requireCondition(!expected.marker.includes('/') && expected.marker !== '..', 'MARKER_CONFIG_INVALID');
    const marker = `${expected.path}/${expected.marker}`;
    const markerStat = await lstat(marker);
    requireCondition(markerStat.isFile() && !markerStat.isSymbolicLink(), 'IDENTITY_MARKER_INVALID');
    const identity = JSON.parse(await readFile(marker, 'utf8'));
    requireCondition(Object.entries(expected.identity).every(([key, value]) => identity[key] === value),
      'STORAGE_IDENTITY_MISMATCH');
    for (const required of expected.required ?? []) {
      requireCondition(required.path && !required.path.startsWith('/') &&
        !required.path.split('/').includes('..'), 'STATE_CONFIG_INVALID');
      const state = await lstat(`${expected.path}/${required.path}`);
      requireCondition(!state.isSymbolicLink() && (required.directory ? state.isDirectory() :
        state.isFile() && (required.format === 'json' || state.size > 0)), 'REQUIRED_STATE_ABSENT');
      if (required.private) requireCondition((state.mode & 0o077) === 0, 'PRIVATE_STATE_PERMISSIONS_INVALID');
      if (required.format === 'json') {
        const value = await readJsonStable(dependencies, `${expected.path}/${required.path}`);
        if (required.identity) requireCondition(value && Object.entries(required.identity).every(
          ([key, expectedValue]) => value[key] === expectedValue), 'REQUIRED_STATE_IDENTITY_MISMATCH');
      }
    }
    warning = checkCapacity(await statfs(expected.path, { bigint: true }), expected.capacity ?? {}) || warning;
  }
  if (config.scopedLiveSync !== undefined) await verifyScopedLiveSync(config.scopedLiveSync, config, dependencies);
  else await verifyObservedFiles(config, dependencies);
  return { warning };
}

export async function boundedCheck(operation, milliseconds) {
  let timer;
  try {
    return await Promise.race([
      operation(),
      new Promise((_, reject) => { timer = setTimeout(() => reject(new Error('STORAGE_CHECK_TIMEOUT')), milliseconds); }),
    ]);
  } finally {
    clearTimeout(timer);
  }
}

async function waitForBlockGrant(config) {
  const roles = config.mounts.filter(mount => mount.blockRole).map(mount => mount.blockRole);
  if (!roles.length) return;
  const deadline = Date.now() + 240000;
  while (Date.now() < deadline) {
    const release = await boundedCheck(() => readJsonStable(fs, config.releaseFile), 5000);
    if (exactRelease(config, release) && roles.every(role => blockDevice(release, role))) return;
    await new Promise(resolve => setTimeout(resolve, 500));
  }
  throw new Error('OWNER_NOT_RELEASED');
}

async function main() {
  process.umask(0o077);
  const [configFile, command, ...args] = process.argv.slice(2);
  requireCondition(configFile && command && process.env.POD_UID && process.env.NODE_NAME, 'INVOCATION_INVALID');
  const config = JSON.parse(await fs.readFile(configFile, 'utf8'));
  config.podUID = process.env.POD_UID;
  config.node = process.env.NODE_NAME;
  const check = () => boundedCheck(() => verify(config), 5000);
  await waitForBlockGrant(config);
  await check(); // No child starts before expected mounts, state and release pass.
  // Suppress unreviewed application logs: upstream output can contain settings
  // or note content. Application-specific sanitized health is a separate gate.
  const child = spawn(command, args, { detached: true, stdio: 'ignore' });
  child.on('spawn', () => console.error('PILOT_GUARD_CHILD_STARTED'));
  let stopping = false;
  let failedStop = false;
  let busy = false;
  let interval;
  function stop(failed) {
    if (stopping) return;
    stopping = true;
    failedStop = failed;
    clearInterval(interval);
    // Do not include exceptions, filesystem paths, credentials or file contents.
    console.error(failed ? 'PILOT_GUARD_STOPPED_UNSAFE' : 'PILOT_GUARD_SHUTDOWN');
    try { process.kill(-child.pid, 'SIGTERM'); } catch { /* child may already have exited */ }
    setTimeout(() => {
      console.error('PILOT_GUARD_FORCED_STOP');
      try { process.kill(-child.pid, 'SIGKILL'); } catch { /* already exited */ }
      process.exit(1);
    }, 15000);
  }
  child.on('error', () => stop(true));
  child.on('exit', code => {
    clearInterval(interval);
    process.exit(stopping ? (failedStop || code !== 0 ? 1 : 0) : (code === 0 ? 0 : 1));
  });
  process.on('SIGTERM', () => stop(false));
  process.on('SIGINT', () => stop(false));
  interval = setInterval(async () => {
    if (busy || stopping) return;
    busy = true;
    try {
      const result = await check();
      if (result.warning) console.error('PILOT_GUARD_CAPACITY_WARNING');
    } catch (error) {
      console.error('PILOT_GUARD_FAILURE reason=' + diagnosticCode(error));
      stop(true);
    } finally {
      busy = false;
    }
  }, 2000);
}

if (process.argv[1] && import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href) {
  main().catch(error => {
    console.error('PILOT_GUARD_START_REFUSED');
    console.error('PILOT_GUARD_FAILURE reason=' + diagnosticCode(error));
    process.exit(1);
  });
}
