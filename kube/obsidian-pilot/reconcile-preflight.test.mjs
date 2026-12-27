import test from 'node:test';
import assert from 'node:assert/strict';
import {compareInventories, revisionInventory, requireStableRemote, checkPhysicalNote} from './reconcile-preflight.mjs';
const row = (id, rev = '1-a', deleted = false) => ({id, changes: [{rev}], deleted});
test('exact local/remote revisions and tombstones match regardless of ordering', () => {
  const result = compareInventories([row('b'), row('a', '2-b', true)], [row('a', '2-b', true), row('b')]);
  assert.equal(result.documents, 2); assert.equal(result.deleted, 1);
  assert.match(result.revisionInventorySHA256, /^[0-9a-f]{64}$/);
});
test('local/design docs are not treated as replicated vault state', () => {
  assert.deepEqual(revisionInventory([row('_design/derived'), row('_local/checkpoint'), row('a')]),
    revisionInventory([row('a')]));
});
for (const [label, remote] of Object.entries({missing: [], extra: [row('a'), row('b')],
  changed: [row('a', '2-b')], deletion: [row('a', '1-a', true)],
  conflict: [{id: 'a', changes: [{rev: '1-a'}, {rev: '1-b'}]}], duplicate: [row('a'), row('a')]})) {
  test(`refuses ${label} remote state`, () => assert.throws(() => compareInventories([row('a')], remote)));
}
test('opaque feed token can differ from stable database-info token for complete feed', () => {
  const info = {update_seq: 'opaque-info', doc_count: 1, doc_del_count: 0};
  requireStableRemote(info, {last_seq: 'opaque-feed', pending: 0, results: [row('a')]}, info);
});
test('changing database-info, pending or incomplete feeds refuse', () => {
  const info = {update_seq: 'opaque-info', doc_count: 1, doc_del_count: 0};
  const feed = {last_seq: 'opaque-feed', pending: 0, results: [row('a')]};
  assert.throws(() => requireStableRemote(info, feed, {...info, update_seq: 'changed'}));
  assert.throws(() => requireStableRemote(info, {...feed, pending: 1}, info));
  assert.throws(() => requireStableRemote(info, {...feed, results: []}, info));
});
test('only byte-identical mtime drift can be reviewed without a content rollback', () => {
  const doc = {size: 4, mtime: 1000}, info = {size: 4, mtimeMs: 791478};
  assert.equal(checkPhysicalNote(doc, info, Buffer.from('same'), Buffer.from('same')), true);
  assert.equal(checkPhysicalNote(doc, {...info, mtimeMs: 1000}, Buffer.from('same'), Buffer.from('same')), false);
  assert.throws(() => checkPhysicalNote(doc, info, Buffer.from('same'), Buffer.from('evil')));
  assert.throws(() => checkPhysicalNote(doc, {...info, size: 5}, Buffer.from('same'), Buffer.from('same')));
  assert.throws(() => checkPhysicalNote({...doc, mtime: undefined}, info, Buffer.from('same'), Buffer.from('same')));
});
