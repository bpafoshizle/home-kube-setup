// Runs only in transaction Pods; raw files and credentials never leave the
// source mounts, projected Secrets, tmpfs, or authenticated encrypted bundle.
import * as fs from 'node:fs/promises';
import {boundedCheck, parseMounts, verify} from './guard.mjs';
import {publishWeeklyBackup, stageWeeklyBackup, verifyArchive} from './backup-archive.mjs';
import {readSyncParameters} from './livesync-sync-parameters.mjs';

const uid = process.env.POD_UID;
const node = process.env.NODE_NAME;
const readJSON = async file => JSON.parse(await fs.readFile(file, 'utf8'));
const destination = '/backups/weekly';
function requireCondition(ok) {
  if (!ok) throw new Error('WEEKLY_CAPTURE_REFUSED');
}

async function destinationCheck(plan) {
  const mounts = parseMounts(await fs.readFile('/proc/self/mountinfo', 'utf8'));
  const actual = mounts.filter(mount => mount.path === '/backups');
  requireCondition(actual.length === 1 && ['nfs', 'nfs4'].includes(actual[0].type) &&
    actual[0].source === plan.destinationSource);
  const marker = '/backups/.weekly-backup-destination.json';
  requireCondition((await fs.lstat(marker)).isFile());
  const identity = await readJSON(marker);
  requireCondition(identity.vault === plan.vault && identity.purpose === 'weekly-clean-backup' &&
    identity.pvUID === plan.destinationPVUID);
}

async function sourceCheck(plan) {
  requireCondition(plan.blockRoles.includes('cortex') && plan.blockRoles.every(role => ['sync','cortex'].includes(role)));
  const blockPaths = plan.blockRoles.map(role => role === 'sync' ? '/data' : '/cortex');
  const mountinfo = await fs.readFile('/proc/self/mountinfo', 'utf8');
  for (const path of ['/vault', '/data', '/cortex', '/work']) {
    const rows = mountinfo.trimEnd().split('\n').map(line => line.split(' - ').map(side => side.split(' ')))
      .filter(([left]) => left[4] === path);
    requireCondition(rows.length === 1);
    const [[left, right]] = rows;
    if (path === '/work') requireCondition(right[0] === 'tmpfs');
    else requireCondition(left[5].split(',').includes('ro'));
    if (blockPaths.includes(path)) {
      const options = right[2].split(',');
      requireCondition(options.includes('ro') && (options.includes('noload') || options.includes('norecovery')));
    }
  }
  requireCondition((await fs.readFile('/proc/swaps', 'utf8')).trim().split('\n').length === 1);
  const owner = {podUID: uid, node, releaseFile: '/proof/release.json'};
  await verify({...plan.livesync, ...owner});
  const cortex = structuredClone(plan.cortex);
  cortex.mounts.find(mount => mount.path === '/data').path = '/cortex';
  await verify({...cortex, ...owner});
  await destinationCheck(plan);
}

async function waitProof(plan) {
  const deadline = Date.now() + 180000;
  while (Date.now() < deadline) {
    let proof;
    try { proof = await readJSON('/proof/release.json'); }
    catch (error) { if (error.code !== 'ENOENT') throw error; }
    if (proof) {
      const age = Date.now() - Date.parse(proof.observedAt);
      requireCondition(proof.vault === plan.vault && proof.transactionID === plan.transactionID &&
        proof.podUID === uid && proof.node === node && proof.mountedDeviceVerified === true && age >= 0 && age < 180000);
      return proof;
    }
    await new Promise(resolve => setTimeout(resolve, 500));
  }
  throw new Error('WEEKLY_CAPTURE_REFUSED');
}

async function capture(plan, key) {
  const proof = await waitProof(plan);
  const check = () => boundedCheck(() => sourceCheck(plan), 5000);
  await check();
  const roots = {vault: '/vault', livesync: '/data', cortex: '/cortex', configuration: '/work/configuration'};
  await fs.mkdir(roots.configuration, {mode: 0o700});
  await fs.writeFile(`${roots.configuration}/configuration.json`, JSON.stringify({
    ...plan, stoppedOwner: plan.stopProof, captureUID: uid,
  }), {flag: 'wx', mode: 0o600});
  const chapKeys = ['node.session.auth.username', 'node.session.auth.password'];
  for (const [directory, names] of [
    ...plan.blockRoles.map(role => ['/chap-' + role, chapKeys]),
    ['/auth', ['token']],
  ]) {
    const fields = {};
    for (const name of names) fields[name] = await fs.readFile(`${directory}/${name}`, 'utf8');
    requireCondition(Object.values(fields).every(Boolean));
    await fs.writeFile(`${roots.configuration}/${directory.slice(1)}.json`, JSON.stringify(fields),
      {flag: 'wx', mode: 0o600});
  }
  const settings = await readJSON('/data/.livesync/settings.json');
  requireCondition(typeof settings.couchDB_PASSWORD === 'string' && settings.couchDB_PASSWORD.length > 0 &&
    typeof settings.passphrase === 'string' && settings.passphrase.length > 0);
  let syncParameters;
  if (plan.livesync.scopedLiveSync.layout === '1.0.58') {
    syncParameters = await readSyncParameters(settings);
    await fs.writeFile(`${roots.configuration}/livesync-sync-parameters.json`, JSON.stringify(syncParameters.parameters),
      {flag: 'wx', mode: 0o600});
  }
  const receipt = await stageWeeklyBackup({destination, roots, key, vault: plan.vault,
    transactionID: plan.transactionID, sourceCheck: check, emptyDirectoryProofs: proof.emptyDirectoryProofs});
  const result = await verifyArchive(`${destination}/.pending-${receipt.generation}/bundle.enc`, key, receipt);
  requireCondition(result.inventorySHA256 === receipt.inventorySHA256);
  if (syncParameters) {
    const verified = await readSyncParameters(settings);
    requireCondition(verified.revision === syncParameters.revision);
  }
  await check();
  return {transactionID: plan.transactionID, generation: receipt.generation,
    inventorySHA256: receipt.inventorySHA256, files: result.files, bytes: result.bytes,
    authenticatedReadback: true, inventoryVerified: true, durablyPublished: true,
    ...(syncParameters ? {livesyncSyncParametersCaptured: true} : {})};
}

async function main() {
  process.umask(0o077);
  const plan = await readJSON('/plan/plan.json');
  requireCondition(uid && node === plan.node);
  await boundedCheck(() => destinationCheck(plan), 5000);
  const key = await fs.readFile('/key/key.bin');
  try {
    requireCondition(key.length === 32);
    const result = process.argv[2] === 'capture' ? await capture(plan, key) :
      await publishWeeklyBackup({...plan.publication, destination, key, vault: plan.vault,
        transactionID: plan.transactionID, keep: plan.keep});
    console.log(JSON.stringify({podUID: uid, ...result}));
  } finally { key.fill(0); }
}

main().catch(() => { console.error('WEEKLY_CAPTURE_REFUSED'); process.exit(1); });
