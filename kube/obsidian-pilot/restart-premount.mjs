// Recovery-only init. Apps cannot start before independent exact mounted proof.
import * as fs from 'node:fs/promises';
import {createRequire} from 'node:module';
import {verify} from '/guard/guard.mjs';
import {tree} from '/recovery/reconcile-preflight.mjs';
let stage = 'await-mounted-proof';
function demand(value) { if (!value) throw new Error('RESTART_PREMOUNT_REFUSED'); }
async function main() {
  demand(process.getuid() === 1000 && process.env.POD_UID && process.env.NODE_NAME === 'bletchley002');
  let proof;
  const end = Date.now() + 240000;
  while (Date.now() < end) {
    proof = JSON.parse(await fs.readFile('/recovery/mount-proof.json', 'utf8'));
    if (proof.approved === true) break;
    await new Promise(resolve => setTimeout(resolve, 1000));
  }
  demand(proof.approved === true && proof.podUID === process.env.POD_UID && proof.node === process.env.NODE_NAME &&
    proof.exactMountedIdentity === true && proof.otherWorkersIdle === true &&
    proof.lunUUID === '9a583351-01a2-45f5-abed-b38a476594dd' &&
    proof.filesystemUUID === '256f8624-4e9c-45eb-95de-9103c3c955fe' &&
    Number.isFinite(Date.parse(proof.observedAt)) && Date.parse(proof.observedAt) <= Date.now() &&
    Date.now() - Date.parse(proof.observedAt) < 300000);
  stage = 'verify-normal-owner-guard';
  const config = JSON.parse(await fs.readFile('/guard/cortex.json', 'utf8'));
  config.podUID = process.env.POD_UID; config.node = process.env.NODE_NAME;
  await verify(config);
  stage = 'recheck-reconciled-source-trees';
  demand(await tree('/vault') === proof.vaultTreeSHA256 && await tree('/sync') === proof.syncTreeSHA256);
  stage = 'check-original-db-and-empty-authorization';
  const require = createRequire(process.cwd() + '/package.json');
  const Database = require('better-sqlite3');
  for (const name of ['oauth', 'index']) {
    const db = new Database(`/data/${name}.db`, {readonly: true, fileMustExist: true});
    try {
      demand(db.prepare('SELECT sqlite_version() AS version').get().version === '3.53.4');
      const result = db.pragma('integrity_check');
      demand(result.length === 1 && Object.values(result[0])[0] === 'ok' && db.pragma('foreign_key_check').length === 0);
      if (name === 'oauth') for (const table of ['clients', 'refresh_tokens', 'revoked_tokens', 'consumed_refresh_tokens', 'revoked_clients']) {
        demand(db.prepare(`SELECT count(*) AS n FROM ${table}`).get().n === 0);
      }
    } finally { db.close(); }
  }
  console.log(JSON.stringify({podUID: process.env.POD_UID, independentMountProofPassed: true,
    normalOwnerGuardPassed: true, sqlite3534ChecksPassed: true, persistedAuthorizationEmpty: true}));
}
main().catch(() => {
  console.error('RESTART_PREMOUNT_REFUSED stage=' + stage);
  // Do not automatically retry checks or open either app after a refusal.
  setInterval(() => {}, 60000);
});
