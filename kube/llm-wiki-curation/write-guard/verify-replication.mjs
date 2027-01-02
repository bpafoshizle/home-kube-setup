// Real Cortex, two real LiveSync CLI databases, and a disposable CouchDB.
// All writes are to synthetic Docker volumes on an internal network.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

const prefix = `curation-${randomUUID().slice(0, 8)}`;
const syncImage = 'llm-wiki-livesync-guard:synthetic';
const cortexImage = 'llm-wiki-cortex-guard:synthetic';
const couchImage = 'couchdb:3.5.1';
const adminToken = 'synthetic-couchdb-admin-password-only-12345';
const peerToken = 'synthetic-couchdb-password-only-12345';
const runnerToken = 'synthetic-guard-credential-only-12345';
const ordinaryToken = 'synthetic-ordinary-cortex-credential-12345';
const productionShape = process.argv.includes('--production-shape');
const runtime = productionShape ? ['-e', 'CURATION_GUARD_MODE=production'] : [];
const settingsPath = productionShape ? '/data/.livesync/settings.json' : '/data/fixture-settings.json';
const volumes = ['lock', 'vault', 'server', 'peer'];
const containers = [];
const notePath = 'concepts/Synthetic Hours.md';
const original = 'The fictional library opens at nine.\n';
const human = 'The fictional library now opens at ten.\n';
const modelOption = process.argv.indexOf('--model');
const model = modelOption === -1 ? 'glm-5.4' : process.argv[modelOption + 1];
assert(model && /^[A-Za-z0-9][A-Za-z0-9._:/-]{0,99}$/.test(model), 'Invalid fixture model');
const curated = process.argv.includes('--ollama') ? modelFixture(model) :
  'A synthetic update preserves the ten o’clock opening.\n';
const pending = 'A newer synthetic edit is already committed remotely.\n';
const settings = {
  couchDB_URI: 'http://db:5984', couchDB_DBNAME: 'fixture', couchDB_USER: 'synthetic',
  couchDB_PASSWORD: peerToken, encrypt: true, passphrase: 'synthetic-end-to-end-encryption-fixture-only',
  isConfigured: true, liveSync: true, useIndexedDBAdapter: false,
  pathNormalizationVersion: productionShape ? 0 : 1,
  resolveConflictsByNewerFile: false, writeLogToTheFile: false,
};

function modelFixture(modelName) {
  const token = readFileSync(0, 'utf8').trim();
  if (!token) throw new Error('OLLAMA_FIXTURE_KEY_REQUIRED');
  // Exercise the same production adapter with hard-coded fictional content.
  // The bearer is passed only on stdin, not argv or Docker configuration.
  return execFileSync('python3', ['-c', `
import sys
from curate import Ollama
source = "The fictional library moved its Saturday opening from nine to ten."
context = [("fixture", "Concept",
            "# Fictional library Saturday opening\\n\\nThe fictional library opens at nine on Saturdays.")]
proposal = Ollama("https://ollama.com", sys.argv[1], sys.stdin.read().strip(), False).propose(source, context)
for item in proposal["items"]:
    evidence = item["evidence"]
    if item["target"] == 0 and evidence in source and evidence.strip() and "\\n" not in evidence:
        sys.stdout.write("Synthetic cited update: " + evidence.strip() + "\\n")
        break
else:
    raise SystemExit("OLLAMA_SYNTHETIC_PROPOSAL_REFUSED")
`, modelName], {input: token, encoding: 'utf8', timeout: 190_000,
    cwd: fileURLToPath(new URL('../', import.meta.url)),
    env: {...process.env, PYTHONDONTWRITEBYTECODE: '1'},
    stdio: ['pipe', 'pipe', 'pipe']});
}

function docker(args, input) {
  try {
    return execFileSync('docker', args, {input, encoding: 'utf8', timeout: 90_000,
      stdio: ['pipe', 'pipe', 'pipe']}).trim();
  } catch (error) {
    // Every container and credential in this fixture is disposable.
    console.error(error.stderr, error.stdout);
    throw error;
  }
}

const mount = (name, path) => ['-v', `${prefix}-${name}:${path}`];
const runNode = (name, script) => docker(['exec', '-i', name, 'node', '--input-type=module', '-'], script);
const sync = (side, ...args) => {
  const entry = ['run', '--rm', '-i', '--network', prefix, '--user', '1000:1000',
    ...mount(side, '/data'), ...mount('lock', '/write-coordination'), ...runtime];
  if (side === 'server') entry.push(...mount('vault', '/vault'));
  entry.push('--entrypoint', 'livesync-cli', syncImage);
  if (side === 'server' && args[0] !== 'init-settings') entry.push('--vault', '/vault');
  return input => docker([...entry, ...args], input);
};

try {
  docker(['network', 'create', '--internal', prefix]);
  for (const volume of volumes) {
    const opts = volume === 'lock' && productionShape ?
      ['--opt', 'type=tmpfs', '--opt', 'device=tmpfs', '--opt', 'o=size=1m,uid=1000,gid=1000,mode=0700'] : [];
    docker(['volume', 'create', ...opts, `${prefix}-${volume}`]);
  }
  docker(['run', '--rm', '--network', 'none', ...mount('lock', '/write-coordination'),
    ...mount('vault', '/vault'), ...mount('server', '/server'), ...mount('peer', '/peer'),
    '--entrypoint', '/bin/sh', syncImage, '-ec',
    'mkdir -p /vault/concepts /server/.livesync /peer/.livesync; touch /write-coordination/vault.lock; ' +
     (productionShape ? '' : 'printf "disposable synthetic vault\\n" > /vault/.curation-fixture; ') +
    'chown -R 1000:1000 /vault /server /peer /write-coordination; chmod 0600 /write-coordination/vault.lock']);
  containers.push(`${prefix}-db`);
  docker(['run', '-d', '--name', containers.at(-1), '--network', prefix, '--network-alias', 'db',
    '-e', 'COUCHDB_USER=fixture-admin', '-e', `COUCHDB_PASSWORD=${adminToken}`, couchImage]);
  containers.push(`${prefix}-cortex`);
  docker(['run', '-d', '--name', containers.at(-1), '--network', prefix, '--read-only',
    ...mount('vault', '/vault'), ...mount('lock', '/write-coordination'),
    '--tmpfs', '/data:uid=1000,gid=1000,mode=0700', '--tmpfs', '/tmp:uid=1000,gid=1000,mode=0700',
    '-e', 'VAULT_PATH=/vault', '-e', 'INDEX_DB_PATH=/data/index.db', '-e', 'PUBLIC_URL=http://127.0.0.1:8000',
    '-e', 'MEMORY_ENABLED=false', '-e', 'EMBEDDING_ENABLED=false', '-e', 'RERANK_MODE=none',
    '-e', 'READONLY_MODE=false', '-e', `MCP_AUTH_TOKEN=${ordinaryToken}`, '-e', `CURATION_MCP_TOKEN=${runnerToken}`,
    ...(productionShape ? runtime : ['-e', `CURATION_COUCH_SETTINGS=${settingsPath}`]),
    cortexImage, 'node', 'dist/src/vault-mcp/server.js']);

  const prepare = `
import assert from 'node:assert/strict';
import {writeFileSync} from 'node:fs';
import {setTimeout} from 'node:timers/promises';
const auth = 'Basic ' + Buffer.from(${JSON.stringify('fixture-admin:' + adminToken)}).toString('base64');
for (let i = 0; ; i++) {
  const ok = await fetch('http://db:5984/_up', {headers: {authorization: auth}}).then(r => r.ok).catch(() => false);
  if (ok) break;
  assert(i < 60, "CouchDB did not start");
  await setTimeout(250);
}
for (const db of ['_users','_replicator','_global_changes','fixture']) {
  const res = await fetch('http://db:5984/' + db, {method: 'PUT', headers: {authorization: auth}});
  assert([201, 202, 412].includes(res.status), db + ' failed');
}
async function put(path, body) {
  const res = await fetch('http://db:5984/' + path, {method: 'PUT',
    headers: {authorization: auth, 'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  assert(res.ok, path + ' setup failed');
}
await put('_users/org.couchdb.user:synthetic', {
  name: 'synthetic', type: 'user', roles: [], password: ${JSON.stringify(peerToken)},
});
await put('fixture/_security', {admins: {names: ['fixture-admin']}, members: {names: ['synthetic']}});
${productionShape ? '' : `writeFileSync(${JSON.stringify(settingsPath)}, ${JSON.stringify(JSON.stringify(settings))}, {mode: 0o600});`}
`;
  runNode(containers.at(-1), prepare);

  for (const side of ['peer', 'server']) {
    sync(side, 'init-settings', '/data/.livesync/settings.json')();
    docker(['run', '--rm', '-i', '--network', 'none', '--user', '1000:1000', ...mount(side, '/data'),
      '--entrypoint', 'node', syncImage, '--input-type=module', '-'], `
import {readFileSync, writeFileSync} from 'node:fs';
const path = '/data/.livesync/settings.json';
const settings = JSON.parse(readFileSync(path));
Object.assign(settings, {
  ...${JSON.stringify(settings)}, deviceAndVaultName: ${JSON.stringify(side)},
});
writeFileSync(path, JSON.stringify(settings));
`);
  }

  const cortex = `${prefix}-cortex`;
  const bridge = `${prefix}-bridge`;
  if (productionShape) {
    // Leave the daemon stopped for deterministic pending-edit interleavings.
    // The final check exercises the same bridge through the daemon entry point.
    docker(['run', '-d', '--name', bridge, '--network', prefix, '--user', '1000:1000',
      ...mount('server', '/data'), ...mount('vault', '/vault'), ...mount('lock', '/write-coordination'),
      ...runtime, '--entrypoint', 'node', syncImage, '--input-type=module', '-e', `
        import {readFileSync} from 'node:fs';
        import {startAuthorityBridge} from '/opt/curation-guard/bridge.mjs';
        await startAuthorityBridge('/vault', JSON.parse(readFileSync(${JSON.stringify(settingsPath)})));
      `]);
    containers.push(bridge);
  }

  const rpcScript = `
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {setTimeout} from 'node:timers/promises';
const url = 'http://127.0.0.1:8000';
for (let i = 0; ; i++) {
  if (await fetch(url + '/healthz').then(r => r.ok).catch(() => false)) break;
  assert(i < 60, "Cortex did not start");
  await setTimeout(250);
}
async function post(method, params, route = '/mcp/curation', token = process.env.CURATION_MCP_TOKEN) {
  return fetch(url + route, {method: 'POST', headers: {'Content-Type': 'application/json',
    authorization: 'Bearer ' + token}, body: JSON.stringify({jsonrpc: '2.0', id: 1, method, params})});
}
assert.equal((await post('tools/list', {}, '/mcp/curation', process.env.MCP_AUTH_TOKEN)).status, 401);
assert.equal((await post('tools/list', {}, '/mcp')).status, 401);
async function call(name, args) {
  const response = await post('tools/call', {name, arguments: args});
  assert.equal(response.status, 200);
  const out = (await response.json()).result;
  assert(!out.isError, out.content[0].text);
  return out.content[0].text;
}
const path = ${JSON.stringify(notePath)};
const read = () => call('vault_read_note', {path});
const write = async (expected_sha256, content) => JSON.parse(
  await call('vault_write_note_if_revision', {path, expected_sha256, content}));
const sha = (text) => createHash('sha256').update(text).digest('hex');
`;

  sync('peer', 'put', notePath)(original);
  sync('peer', 'sync')();
  sync('server', 'sync')();
  sync('server', 'mirror')();
  let revision;
  try {
    revision = runNode(cortex, rpcScript + `
    assert.deepEqual((await (await post('curation/ready')).json()).result, {ready: true});
    const bytes = await read();
    assert.equal(bytes, ${JSON.stringify(original)});
    console.log(sha(bytes));
    `);
  } catch (error) {
    if (productionShape) execFileSync('docker', ['logs', bridge], {stdio: 'inherit'});
    throw error;
  }

  sync('peer', 'put', notePath)(human);
  sync('peer', 'sync')();
  sync('server', 'sync')();
  const holder = `${prefix}-holder`;
  docker(['run', '-d', '--name', holder, '--network', 'none', '--user', '1000:1000',
    ...mount('lock', '/write-coordination'), '--entrypoint', '/usr/bin/flock', syncImage,
    '--exclusive', '/write-coordination/vault.lock', '/bin/sh', '-ec',
    'touch /write-coordination/fixture-held; while [ ! -f /write-coordination/fixture-release ]; do sleep 0.1; done']);
  containers.push(holder);
  runNode(holder, `
    import assert from 'node:assert/strict';
    import {existsSync} from 'node:fs';
    import {setTimeout} from 'node:timers/promises';
    for (let i = 0; !existsSync('/write-coordination/fixture-held'); i++) {
      assert(i < 40);
      await setTimeout(100);
    }
  `);
  const receiver = `${prefix}-receiver`;
  docker(['run', '-d', '--name', receiver, '--network', prefix, '--user', '1000:1000',
    ...mount('server', '/data'), ...mount('vault', '/vault'), ...mount('lock', '/write-coordination'),
    ...runtime, '--entrypoint', 'livesync-cli', syncImage, '--vault', '/vault', 'mirror']);
  containers.push(receiver);
  try {
    runNode(receiver, `
      import assert from 'node:assert/strict';
      import {readFileSync, readdirSync} from 'node:fs';
      import {setTimeout} from 'node:timers/promises';
      function waitingForLock() {
        return readdirSync('/proc').filter(name => /^\\d+$/.test(name)).some(pid => {
          try { return readFileSync('/proc/' + pid + '/cmdline').toString().startsWith('/usr/bin/flock\\0'); }
          catch { return false; }
        });
      }
      for (let i = 0; !waitingForLock(); i++) {
        assert(i < 60, 'LiveSync did not wait on the shared lock');
        await setTimeout(100);
      }
      assert.equal(readFileSync('/vault/' + ${JSON.stringify(notePath)}, 'utf8'), ${JSON.stringify(original)});
    `);
  } finally {
    runNode(holder, `import {writeFileSync} from 'node:fs';
      writeFileSync('/write-coordination/fixture-release', '');`);
  }
  assert.equal(docker(['wait', receiver]), '0');
  sync('server', 'mirror')();
  const outcome = runNode(`${prefix}-cortex`, rpcScript + `
    assert.equal(await read(), ${JSON.stringify(human)});
    assert.deepEqual(await write(${JSON.stringify(revision)}, ${JSON.stringify(curated)}), {status: 'conflict'});
    assert.deepEqual(await write(null, ${JSON.stringify(curated)}), {status: 'conflict'});
    assert.equal(await read(), ${JSON.stringify(human)});
    assert.deepEqual(await write(sha(await read()), ${JSON.stringify(curated)}),
      {status: 'written', sha256: sha(${JSON.stringify(curated)})});
    assert.equal(await read(), ${JSON.stringify(curated)});
    assert.deepEqual(await write(sha(${JSON.stringify(human)}), ${JSON.stringify(curated)}), {status: 'conflict'});
    const refused = await post('tools/call', {
      name: 'vault_write_note_if_revision',
      arguments: {path: 'Sources/Clippings/Synthetic.md', expected_sha256: null, content: 'not permitted'},
    });
    assert((await refused.json()).result.isError);
    const newPath = 'concepts/Synthetic New.md';
    const create = await call('vault_write_note_if_revision',
      {path: newPath, expected_sha256: null, content: 'A new synthetic concept.\\n'});
    assert.deepEqual(JSON.parse(create), {status: 'written', sha256: sha('A new synthetic concept.\\n')});
    console.log('LiveSync waited on the shared lock; its edit was preserved and a fresh guarded write landed once');
  `);
  console.log(outcome);
  sync('server', 'sync')();
  sync('server', 'mirror')();
  sync('peer', 'sync')();
  assert(sync('peer', 'cat', notePath)().includes(curated.trim()));
  console.log('The other LiveSync peer received the curated revision');

  console.log(runNode(`${prefix}-cortex`, rpcScript + `
    import {writeFileSync} from 'node:fs';
    const remote = await read();
    const file = '/vault/' + path;
    const local = 'A synthetic human edit has not been uploaded yet.\\n';
    writeFileSync(file, local);
    assert.deepEqual(await write(sha(remote), 'A curator must not displace the local edit.\\n'), {status: 'conflict'});
    assert.equal(await read(), remote);
    const {readFileSync} = await import('node:fs');
    assert.equal(readFileSync(file, 'utf8'), local);
    writeFileSync(file, remote);
    console.log('An unpublished local edit correctly blocked the guarded write');
  `));

  if (process.argv.includes('--pending-remote')) {
    sync('peer', 'put', notePath)(pending);
    sync('peer', 'sync')();
    const result = JSON.parse(runNode(`${prefix}-cortex`, rpcScript + `
      import {readFileSync} from 'node:fs';
      assert.equal(readFileSync('/vault/' + path, 'utf8'), ${JSON.stringify(curated)});
      assert.equal(await read(), ${JSON.stringify(pending)});
      console.log(JSON.stringify(await write(sha(${JSON.stringify(curated)}), 'An update based on outdated local bytes.\\n')));
    `));
    if (result.status === 'written') {
      console.log('NOT QUALIFIED: a committed but unmaterialized LiveSync edit did not block the local write');
      process.exitCode = 2;
    } else {
      assert.deepEqual(result, {status: 'conflict'});
      console.log('An unmaterialized remote edit correctly blocked the guarded write');
    }
  }
  const concurrentWriter = `
    import assert from 'node:assert/strict';
    import {readFileSync} from 'node:fs';
    import {couchAuthority} from '/opt/curation-guard/authority.mjs';
    const api = couchAuthority(JSON.parse(readFileSync(${JSON.stringify(settingsPath)}, 'utf8')));
    const path = process.argv[1];
    assert(await api.write(path, await api.read(path), process.argv[2]));
    process.exit(0);
  `;
  const remoteRace = runNode(productionShape ? bridge : cortex, `
    import assert from 'node:assert/strict';
    import {execFile} from 'node:child_process';
    import {readFileSync} from 'node:fs';
    import {promisify} from 'node:util';
    import {couchAuthority} from '/opt/curation-guard/authority.mjs';
    const settings = JSON.parse(readFileSync(${JSON.stringify(settingsPath)}, 'utf8'));
    const path = ${JSON.stringify(notePath)};
    const human = 'The real CouchDB interleaving preserved this edit.\\n';
    const peer = couchAuthority(settings);
    const before = await peer.read(path);
    let intervened = false;
    const curator = couchAuthority(settings, {transport: async (url, options) => {
      const target = new URL(url);
      if (options?.method === 'PUT' && decodeURIComponent(target.pathname) === '/fixture/' + before.id) {
        assert(!intervened);
        intervened = true;
        await promisify(execFile)(process.execPath,
          ['--input-type=module', '-e', ${JSON.stringify(concurrentWriter)}, path, human], {timeout: 15_000});
      }
      return fetch(url, options);
    }});
    assert.equal((await curator.read(path)).revision, before.revision);
    assert.equal(await curator.write(path, before, 'A rejected concurrent synthetic update.\\n'), false);
    assert(intervened, 'The test must insert a real competing CouchDB PUT');
    assert.equal((await peer.read(path)).bytes.toString(), human);
    console.log('CouchDB refused a stale write after a second peer committed in the read-to-PUT window');

    const latest = await peer.read(path);
    const retryText = 'A commit whose response is intentionally lost.\\n';
    let dropped = false;
    const interrupted = couchAuthority(settings, {transport: async (url, options) => {
      const response = await fetch(url, options);
      if (options?.method === 'PUT' && decodeURIComponent(new URL(url).pathname) === '/fixture/' + latest.id) {
        assert(response.ok);
        dropped = true;
        throw new Error('SYNTHETIC_LOST_COMMIT_RESPONSE');
      }
      return response;
    }});
    await interrupted.read(path);
    await assert.rejects(interrupted.write(path, latest, retryText));
    assert(dropped);
    const recovered = await peer.read(path);
    assert.equal(recovered.bytes.toString(), retryText);
    assert.equal(await peer.write(path, latest, retryText), false);
    assert.equal((await peer.read(path)).revision, recovered.revision);
    console.log('A lost CouchDB response reconciled to the committed bytes; retry created no second revision');
    // The SDK starts a changes listener. The fixture has no further work in this process.
    process.exit(0);
  `);
  console.log(remoteRace.split('\n').filter(line =>
    line.startsWith('CouchDB refused') || line.startsWith('A lost CouchDB')).join('\n'));

  if (productionShape) {
    docker(['stop', '-t', '2', bridge]);
    const daemon = `${prefix}-daemon`;
    docker(['run', '-d', '--name', daemon, '--network', prefix, '--user', '1000:1000', '--read-only',
      ...mount('server', '/data'), ...mount('vault', '/vault'), ...mount('lock', '/write-coordination'),
      ...runtime, '--entrypoint', 'livesync-cli', syncImage, '--vault', '/vault', 'daemon']);
    containers.push(daemon);
    try {
      console.log(runNode(cortex, rpcScript + `
        import {readFileSync} from 'node:fs';
        const fixture = 'A revision published through the actual LiveSync daemon.\\n';
        const ready = async () => (await (await post('curation/ready')).json()).result.ready;
        for (let i = 0; !await ready() ||
            await read() !== readFileSync('/vault/' + path, 'utf8'); i++) {
          assert(i < 60, 'LiveSync daemon bridge or synchronization did not become ready');
          await setTimeout(250);
        }
        assert.deepEqual(await write(sha(await read()), fixture), {status: 'written', sha256: sha(fixture)});
        for (let i = 0; readFileSync('/vault/' + path, 'utf8') !== fixture; i++) {
          assert(i < 60, 'LiveSync daemon did not materialize the guarded revision');
          await setTimeout(250);
        }
        assert.equal(await read(), fixture);
        console.log('The daemon served the private socket and materialized its guarded CouchDB write');
      `));
    } catch (error) {
      execFileSync('docker', ['logs', daemon], {stdio: 'inherit'});
      throw error;
    }
    docker(['stop', '-t', '12', daemon]);
    assert.equal(docker(['inspect', '-f', '{{.State.ExitCode}}', daemon]), '0');
  }
} finally {
  if (containers.length) docker(['rm', '-f', ...containers]);
  for (const volume of volumes) docker(['volume', 'rm', `${prefix}-${volume}`]);
  docker(['network', 'rm', prefix]);
}
