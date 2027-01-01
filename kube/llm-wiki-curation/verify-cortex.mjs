// Exercise a pinned Cortex image on synthetic notes only, with no network
// access or host mounts. This tests stale-revision behavior, not LiveSync.
import assert from 'node:assert/strict';
import {execFileSync, spawnSync} from 'node:child_process';
import {readFileSync} from 'node:fs';

const image = process.argv[2] ?? '';
if (!/^[a-z0-9][a-z0-9._:/-]*@sha256:[a-f0-9]{64}$/.test(image)) {
  console.error('Pass the digest-pinned Cortex image to verify');
  process.exit(1);
}

function docker(args, input) {
  return execFileSync('docker', args, {input, encoding: 'utf8', timeout: 55_000,
    stdio: ['pipe', 'pipe', 'pipe']}).trim();
}

const container = docker([
  'run', '--detach', '--platform', 'linux/arm64', '--network', 'none', '--read-only',
  '--tmpfs', '/vault:uid=1000,gid=1000,mode=0700',
  '--tmpfs', '/data:uid=1000,gid=1000,mode=0700',
  '--tmpfs', '/tmp:uid=1000,gid=1000,mode=0700',
  '-e', 'VAULT_PATH=/vault', '-e', 'INDEX_DB_PATH=/data/index.db',
  '-e', 'PUBLIC_URL=http://127.0.0.1:8000',
  '-e', 'MEMORY_ENABLED=false', '-e', 'EMBEDDING_ENABLED=false', '-e', 'RERANK_MODE=none',
  '-e', 'READONLY_MODE=false', '-e', 'MCP_AUTH_TOKEN=synthetic-qualification-only',
  image, 'node', 'dist/src/vault-mcp/server.js',
]);

function node(source) {
  return docker(['exec', '-i', container, 'node', '--input-type=module', '-'], source);
}

const client = readFileSync(new URL('../obsidian-pilot/mcp-client.mjs', import.meta.url), 'utf8');
const checked = (body) => client + `
  import assert from 'node:assert/strict';
  import {createHash} from 'node:crypto';
  import {setTimeout} from 'node:timers/promises';
  const url = 'http://127.0.0.1:8000';
  for (let attempt = 0; ; attempt++) {
    if (await fetch(url + '/healthz').then(r => r.ok).catch(() => false)) break;
    assert(attempt < 40, 'Cortex failed to become ready');
    await setTimeout(250);
  }
  const cortex = await connectMcp(url + '/mcp', process.env.MCP_AUTH_TOKEN);
  const path = 'Synthetic Hours.md';
  const digest = (text) => createHash('sha256').update(text, 'utf8').digest('hex');
  try { ${body} } finally { await cortex.close(); }
`;

try {
  const snapshot = JSON.parse(node(checked(`
    await cortex.call('vault_write_note', {path, body: 'Original synthetic hours: 09:00.'});
    const original = await cortex.call('vault_read_note', {path});
    assert(original.includes('09:00'));
    console.log(JSON.stringify({
      revision: digest(original),
      conditional: (await cortex.tools()).some(tool => tool.name === 'vault_write_note_if_revision'),
    }));
  `)));

  // A separate process models a write performed outside Cortex after the read.
  node(`import {writeFileSync} from 'node:fs';
    writeFileSync('/vault/Synthetic Hours.md', 'Synthetic human edit: 10:00.\\n');`);

  const outcome = node(checked(`
    const current = await cortex.call('vault_read_note', {path});
    assert(current.includes('Synthetic human edit: 10:00.'));
    const generated = 'Synthetic curator revision: 11:00.\\n';
    if (${snapshot.conditional === true}) {
      const write = (expected) => cortex.call('vault_write_note_if_revision',
        {path, expected_sha256: expected, content: generated});
      assert.deepEqual(await write(${JSON.stringify(snapshot.revision)}), {status: 'conflict'});
      assert.deepEqual(await write(null), {status: 'conflict'});
      assert.equal(await cortex.call('vault_read_note', {path}), current);
      assert.deepEqual(await write(digest(current)), {status: 'written', sha256: digest(generated)});
      assert.equal(await cortex.call('vault_read_note', {path}), generated);
      console.log('Stale revision and create collision refused; fresh revision committed');
    } else {
      await cortex.call('vault_write_note', {path, body: generated, overwrite: true});
      const overwritten = await cortex.call('vault_read_note', {path});
      assert(overwritten.includes('Synthetic curator revision: 11:00.'));
      assert(!overwritten.includes('Synthetic human edit: 10:00.'));
      console.log('NOT QUALIFIED: ordinary Cortex write replaced the intervening edit');
    }
  `));
  console.log(outcome);
  assert(outcome.length > 0);
  if (!snapshot.conditional) process.exitCode = 2;
} catch (error) {
  // This container has only synthetic files and a test token.
  const logs = spawnSync('docker', ['logs', '--tail', '15', container], {encoding: 'utf8'});
  console.error(logs.stdout + logs.stderr);
  throw error;
} finally {
  docker(['rm', '--force', container]);
}
