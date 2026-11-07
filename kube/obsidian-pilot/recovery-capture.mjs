// Explicit one-off crash capture only. No API token, release authority or app.
import * as fs from 'node:fs/promises';
import {constants} from 'node:fs';
import {createHash} from 'node:crypto';
import {verify, boundedCheck} from './guard.mjs';
import {createRecoveryCapture, verifyArchive} from './backup-archive.mjs';

let stage = 'load-explicit-plan';
function demand(value) { if (!value) throw new Error('RECOVERY_CAPTURE_REFUSED'); }
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
async function json(file) { return JSON.parse(await fs.readFile(file, 'utf8')); }
async function syncDirectory(directory) {
  const fd = await fs.open(directory, 'r');
  try { await fd.sync(); } finally { await fd.close(); }
}
function mountAt(text, location) {
  const matches = text.trim().split('\n').map(line => {
    const [left, right] = line.split(' - ');
    return {left: left.split(' '), right: right.split(' ')};
  }).filter(m => m.left[4] === location);
  demand(matches.length === 1);
  return matches[0];
}
async function readonlySources(plan) {
  const mounts = await fs.readFile('/proc/self/mountinfo', 'utf8');
  for (const source of plan.sourceGuard.mounts) {
    const actual = mountAt(mounts, source.path);
    demand(actual.left[5].split(',').includes('ro'));
    if (source.path === '/sources/cortex') {
      demand(actual.right[2].split(',').includes('ro') &&
        actual.right[2].split(',').some(option => ['noload', 'norecovery'].includes(option)));
    }
  }
}
async function guard(plan, includeDestination) {
  await readonlySources(plan);
  const policy = structuredClone(plan.sourceGuard);
  if (includeDestination) policy.mounts.push(plan.destinationGuard);
  policy.podUID = process.env.POD_UID;
  policy.node = process.env.NODE_NAME;
  return boundedCheck(() => verify(policy), 5000);
}
async function waitMountProof(plan) {
  const deadline = Date.now() + 240000;
  while (Date.now() < deadline) {
    const proof = await json('/plan/mount-proof.json');
    if (proof.approved === true) {
      demand(proof.transactionID === plan.transactionID && proof.podUID === process.env.POD_UID &&
        proof.node === process.env.NODE_NAME && proof.filesystemUUID === plan.filesystemUUID &&
        proof.lunUUID === plan.lunUUID && proof.readOnlyNoRecovery === true &&
        Number.isFinite(Date.parse(proof.observedAt)) && Date.parse(proof.observedAt) <= Date.now() &&
        Date.now() - Date.parse(proof.observedAt) < 300000);
      return proof;
    }
    await pause(1000);
  }
  throw new Error('RECOVERY_CAPTURE_REFUSED');
}
async function initialize(plan) {
  stage = 'await-independent-mounted-device-identity';
  await waitMountProof(plan);
  await guard(plan, false);
  stage = 'verify-new-nas-destination';
  const actual = mountAt(await fs.readFile('/proc/self/mountinfo', 'utf8'), '/backups');
  demand(['nfs', 'nfs4'].includes(actual.right[0]) && actual.right[1] === plan.destinationGuard.source);
  const entries = await fs.readdir('/backups');
  if (entries.length === 0) {
    await fs.mkdir('/backups/recovery', {mode: 0o700});
    const fd = await fs.open('/backups/.pilot-recovery-destination.json', 'wx', 0o600);
    try { await fd.writeFile(JSON.stringify(plan.destinationGuard.identity)); await fd.sync(); }
    finally { await fd.close(); }
    await syncDirectory('/backups');
  } else {
    demand(entries.sort().join() === '.pilot-recovery-destination.json,recovery');
    demand(JSON.stringify(await json('/backups/.pilot-recovery-destination.json')) === JSON.stringify(plan.destinationGuard.identity));
  }
  await guard(plan, true);
  console.log(JSON.stringify({destinationInitialized: true, sourceMountsReadOnly: true,
    independentDeviceIdentityApproved: true, applicationStarted: false}));
}
async function treeHash(root, emptyDirectoryProofs = []) {
  const hash = createHash('sha256');
  let files = 0, bytes = 0, visibleNotes = 0;
  async function walk(relative, hidden) {
    const path = relative ? root + '/' + relative : root;
    const info = await fs.lstat(path);
    demand(info.isDirectory() || (info.isFile() && info.nlink === 1));
    hash.update(JSON.stringify([relative, info.isDirectory() ? 'directory' : 'file', info.mode & 0o777, info.isFile() ? info.size : 0]));
    const proof = emptyDirectoryProofs.find(value => value.path === path);
    if (proof) {
      const big = await fs.lstat(path, {bigint: true});
      demand(path === '/sources/cortex/lost+found' && proof.empty === true && info.isDirectory() && info.nlink === 2 &&
        info.uid === proof.ownerUID && JSON.stringify(proof.stamp) ===
          JSON.stringify([big.dev, big.ino, big.mode, big.nlink, big.size, big.mtimeNs, big.ctimeNs].map(String)));
    } else if (info.isDirectory()) {
      for (const name of (await fs.readdir(path)).sort()) await walk(relative ? relative + '/' + name : name, hidden || name.startsWith('.'));
    } else {
      const fd = await fs.open(path, constants.O_RDONLY | constants.O_NOFOLLOW);
      try {
        const dataHash = createHash('sha256');
        const buffer = Buffer.alloc(65536);
        for (let offset = 0; offset < info.size;) {
          const {bytesRead} = await fd.read(buffer, 0, Math.min(buffer.length, info.size - offset), offset);
          demand(bytesRead > 0); offset += bytesRead; dataHash.update(buffer.subarray(0, bytesRead));
        }
        hash.update(dataHash.digest('hex'));
      } finally { await fd.close(); }
      files++; bytes += info.size;
      if (!hidden && relative.endsWith('.md')) visibleNotes++;
    }
  }
  await walk('', false);
  return {sha256: hash.digest('hex'), files, bytes, visibleNotes};
}
async function capture(plan) {
  stage = 'verify-readonly-roots';
  const mountProof = await waitMountProof(plan);
  const emptyDirectoryProofs = mountProof.emptyDirectoryProofs ?? [];
  await guard(plan, true);
  stage = 'verify-private-tmpfs';
  demand(mountAt(await fs.readFile('/proc/self/mountinfo', 'utf8'), '/workspace').right[0] === 'tmpfs');
  demand((await fs.readFile('/proc/swaps', 'utf8')).trim().split('\n').length === 1);
  await fs.mkdir('/workspace/private', {mode: 0o700});
  await fs.mkdir('/workspace/private/configuration', {mode: 0o700});
  stage = 'read-key-projection';
  const key = await fs.readFile('/key/key.bin');
  demand(key.length === 32);
  stage = 'compare-recovery-material-to-source-settings';
  const application = await json('/material/application.json');
  const chap = await json('/material/chap.json');
  const settings = await json('/sources/livesync/.livesync/settings.json');
  demand(application.database === 'obsidian-pilot' && settings.couchDB_DBNAME === application.database &&
    settings.couchDB_USER === application.username && settings.couchDB_PASSWORD === application.password &&
    settings.passphrase === application.e2eePassphrase && chap.username && chap.password);
  stage = 'verify-observed-queue';
  const observed = await json('/sources/livesync/.guard-observed-files.json');
  demand(observed.observed['/vault/.livesync-snapshot.json'] === true &&
    Array.isArray(await json('/sources/vault/.livesync-snapshot.json')));
  stage = 'build-private-recovery-configuration';
  for (const [name, content] of Object.entries({'application.json': application, 'chap.json': chap,
    'recovery-plan.json': {...plan, mountProof, captureKind: 'crash-recovery', cleanWeeklyBackup: false, restartAuthorized: false}})) {
    const fd = await fs.open('/workspace/private/configuration/' + name, 'wx', 0o600);
    try { await fd.writeFile(JSON.stringify(content)); await fd.sync(); } finally { await fd.close(); }
  }
  await fs.copyFile('/plan/backup-archive.mjs', '/workspace/private/configuration/backup-archive.mjs', constants.COPYFILE_EXCL);
  await fs.chmod('/workspace/private/configuration/backup-archive.mjs', 0o600);
  const roots = {vault: '/sources/vault', livesync: '/sources/livesync', cortex: '/sources/cortex',
    configuration: '/workspace/private/configuration'};
  const before = {};
  stage = 'snapshot-source-tree-hashes';
  for (const [name, root] of Object.entries(roots)) before[name] = await treeHash(root, emptyDirectoryProofs);
  demand(Object.values(before).reduce((n, v) => n + v.bytes, 0) < 128 * 1024 * 1024);
  let extracted = false;
  stage = 'seal-and-independently-verify-before-publication';
  const receipt = await createRecoveryCapture({destination: '/backups/recovery', roots, key,
    vault: 'obsidian-pilot', transactionID: plan.transactionID, emptyDirectoryProofs,
    sourceCheck: async () => { await guard(plan, true); },
    verifyCapture: async (archive, metadata) => {
      await verifyArchive(archive, key, metadata, '/workspace/private/restored');
      for (const name of Object.keys(roots)) {
        demand(JSON.stringify(await treeHash('/workspace/private/restored/' + name)) === JSON.stringify(before[name]));
        demand(JSON.stringify(await treeHash(roots[name], emptyDirectoryProofs)) === JSON.stringify(before[name]));
      }
      // Only the freshly created private tmpfs extraction, never source/NAS data.
      await fs.rm('/workspace/private/restored', {recursive: true});
      extracted = true;
    }});
  demand(extracted && receipt.captureKind === 'crash-recovery');
  await guard(plan, true);
  await fs.rm('/workspace/private/configuration', {recursive: true});
  await fs.rmdir('/workspace/private');
  key.fill(0);
  console.log(JSON.stringify({transactionID: plan.transactionID, generation: receipt.generation,
    captureKind: receipt.captureKind, files: receipt.files, bytes: receipt.bytes, inventorySHA256: receipt.inventorySHA256,
    authenticatedDecryptionVerified: true, extractedFilesExactlyMatchedSources: true, sourceFilesUnchanged: true,
    visibleSyntheticNotes: before.vault.visibleNotes, configurationRecoveryIncluded: true,
    cleanWeeklyBackup: false, applicationStarted: false, plaintextRamCopiesRemoved: true}));
}
async function main() {
  process.umask(0o077);
  const plan = await json('/plan/plan.json');
  demand(plan.captureKind === 'crash-recovery' && plan.restartAuthorized === false &&
    plan.node === process.env.NODE_NAME && process.env.POD_UID);
  if (process.argv[2] === 'initialize') await initialize(plan);
  else { demand(process.argv[2] === 'capture'); await capture(plan); }
}
main().catch(() => { console.error('RECOVERY_CAPTURE_REFUSED stage=' + stage); process.exit(1); });
