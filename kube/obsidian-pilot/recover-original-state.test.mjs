import test from 'node:test';
import assert from 'node:assert/strict';
import {checkProof, checkDatabase, requireCheckpoint, requireEmptyAuthorization} from './recover-original-state.mjs';

const now = Date.parse('2026-11-08T02:00:00Z');
const plan = {podUID: 'new-exact-uid', node: 'bletchley002', transactionID: 'exceptional-transaction'};
const env = {POD_UID: plan.podUID, NODE_NAME: plan.node};
function proof() {
  return {approved: true, podUID: plan.podUID, node: plan.node, transactionID: plan.transactionID,
    lunUUID: '9a583351-01a2-45f5-abed-b38a476594dd', filesystemUUID: '256f8624-4e9c-45eb-95de-9103c3c955fe',
    exactMountedIdentity: true, otherWorkersIdle: true, emptyLostFound: true, observedAt: new Date(now).toISOString()};
}
test('accepts fresh exact original-recovery mount proof', () => checkProof(plan, proof(), env, now));
for (const [name, update] of Object.entries({oldPod: {podUID: 'old'}, wrongWorker: {node: 'bletchley003'},
  wrongTransaction: {transactionID: 'other'}, wrongLun: {lunUUID: 'wrong'}, wrongFilesystem: {filesystemUUID: 'wrong'},
  noIdentity: {exactMountedIdentity: false}, unknownOtherWorkers: {otherWorkersIdle: false},
  unprovenLostFound: {emptyLostFound: false}, stale: {observedAt: new Date(now - 300000).toISOString()},
  future: {observedAt: new Date(now + 1).toISOString()}, invalidTime: {observedAt: 'invalid'}})) {
  test(`rejects ${name} mount proof`, () => assert.throws(() => checkProof(plan, {...proof(), ...update}, env, now)));
}
test('rejects candidate/environment identity mismatch', () => {
  assert.throws(() => checkProof({...plan, podUID: 'other'}, proof(), env, now));
  assert.throws(() => checkProof(plan, proof(), {...env, NODE_NAME: 'bletchley003'}, now));
});
test('requires all persisted authorization tables to be empty', () => {
  requireEmptyAuthorization({prepare: () => ({get: () => ({n: 0})})});
  assert.throws(() => requireEmptyAuthorization({prepare: () => ({get: () => ({n: 1})})}));
  assert.throws(() => requireEmptyAuthorization({prepare: () => { throw new Error('missing table'); }}));
});
test('requires pinned SQLite, one OK integrity result and no foreign key problems', () => {
  const db = {prepare: () => ({get: () => ({version: '3.53.4'})}),
    pragma: name => name === 'integrity_check' ? [{integrity_check: 'ok'}] : []};
  checkDatabase(db);
  assert.throws(() => checkDatabase({...db, prepare: () => ({get: () => ({version: '3.45.1'})})}));
  assert.throws(() => checkDatabase({...db, pragma: () => []}));
  assert.throws(() => checkDatabase({...db, pragma: () => [{integrity_check: 'corrupt'}]}));
  assert.throws(() => checkDatabase({...db,
    pragma: name => name === 'integrity_check' ? [{integrity_check: 'ok'}] : [{problem: true}]}));
});
test('requires fully completed TRUNCATE checkpoint, not busy/partial/absent result', () => {
  requireCheckpoint([{busy: 0, log: 0, checkpointed: 0}]);
  for (const result of [[], [{busy: 1, log: 3, checkpointed: 0}], [{busy: 0, log: 3, checkpointed: 2}]]) {
    assert.throws(() => requireCheckpoint(result));
  }
});
