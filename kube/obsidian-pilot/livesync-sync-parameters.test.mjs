import assert from 'node:assert/strict';
import test from 'node:test';
import {readSyncParameters} from './livesync-sync-parameters.mjs';

const id = '_local/obsidian_livesync_sync_parameters';
const settings = {couchDB_URI:'https://fixture.invalid/couch/', couchDB_DBNAME:'synthetic/db',
  couchDB_USER:'fixture', couchDB_PASSWORD:'fixture-secret'};

test('GET the exact database-local document and preserve its payload without the source revision', async () => {
  const document = {_id:id, _rev:'0-1', pbkdf2salt:'opaque-fixture', version:1};
  const result = await readSyncParameters(settings, async (url, options) => {
    assert.equal(url, `https://fixture.invalid/couch/synthetic%2Fdb/${id}`);
    assert.equal(options.method, 'GET');
    assert.equal(options.redirect, 'error');
    assert.equal(options.headers.Authorization, 'Basic ' + Buffer.from('fixture:fixture-secret').toString('base64'));
    return Response.json(document);
  });
  assert.deepEqual(result, {revision:'0-1', parameters:{_id:id, pbkdf2salt:'opaque-fixture', version:1}});
});

test('missing, invalid, oversized, and failed reads refuse without exposing the remote response', async () => {
  for (const response of [
    () => new Response('fixture-secret', {status:404}),
    () => Response.json({_id:'wrong', _rev:'0-1', pbkdf2salt:'fixture-secret'}),
    () => Response.json({_id:id, _rev:'0-1', pbkdf2salt:''}),
    () => Response.json({_id:id, _rev:'0-1', pbkdf2salt:'x'.repeat(17 * 1024)}),
    () => { throw new Error('fixture-secret'); },
  ]) {
    await assert.rejects(readSyncParameters(settings, response), {message:'LIVESYNC_SYNC_PARAMETERS_UNAVAILABLE'});
  }
});
