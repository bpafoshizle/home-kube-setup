// Apply narrowly scoped overlays to reviewed, digest-pinned runtime artifacts.
// An upstream change must be reviewed before updating any expected hash.
const assert = require('node:assert/strict');
const {createHash} = require('node:crypto');
const {readFileSync, writeFileSync} = require('node:fs');

function patch(path, sha256, edits) {
  let source = readFileSync(path, 'utf8');
  assert.equal(createHash('sha256').update(source).digest('hex'), sha256, path);
  for (const [before, after] of edits) {
    assert.equal(source.split(before).length, 2, `Patch anchor changed: ${path}`);
    source = source.replace(before, () => after);
  }
  writeFileSync(path, source);
}

switch (process.argv[2]) {
  case 'livesync': {
    const boundary = '//#region ../../../node_modules/@vrtmrz/livesync-commonlib/dist/platform/node/UnicodeResolvingNodeStorageAdapter.js';
    patch('/app/dist/index.cjs', '60b435e9cec50af84dac0dde650788b7a8f049b36bdd01fa480186b6892ac366', [
      [boundary, `
const withVaultWriteLock = require("/opt/curation-guard/lock.cjs");
for (const method of ["mkdirPath", "removePath", "writePath", "writeBinaryPath", "appendPath", "renamePath", "writeFile"]) {
  const original = NodeStorageAdapter.prototype[method];
  if (typeof original !== "function") throw new Error("LIVESYNC_MUTATION_BOUNDARY_CHANGED");
  NodeStorageAdapter.prototype[method] = function (...args) {
    return withVaultWriteLock(() => original.apply(this, args));
  };
}
${boundary}`],
      ['await writeSettingsAtomically(settingsTextToCommit);\n\t\t\tawait new Promise(() => {});', `await writeSettingsAtomically(settingsTextToCommit);
      if (process.env.CURATION_GUARD_MODE === "production") {
        const {startAuthorityBridge} = await import("/opt/curation-guard/bridge.mjs");
        await startAuthorityBridge(vaultPath, core.services.setting.currentSettings());
      }
      await new Promise(() => {});`],
    ]);
    break;
  }
  case 'cortex':
    patch('/app/dist/src/utils/file-write-lock.js', 'df1b71f1a1ffbe2aaddb4e572f3db5907c756c47b107c50dd36b7d2191939baf', [
      ['import { resolve }', 'import withVaultWriteLock from "/opt/curation-guard/lock.cjs";\nimport { resolve }'],
      ['previousWrite.then(operation, operation)', 'previousWrite.then(() => withVaultWriteLock(operation), () => withVaultWriteLock(operation))'],
      ['Promise.resolve().then(operation)', 'Promise.resolve().then(() => withVaultWriteLock(operation))'],
    ]);
    patch('/app/dist/src/vault-mcp/server.js', '1e179d538bf24397fddc3904ba739cd34d88dacaa41d961494302ca53f59fd6c', [
      ['/** MCP server entry point', 'import {registerCurationEndpoint} from "/opt/curation-guard/endpoint.mjs";\n/** MCP server entry point'],
      ['app.disable("x-powered-by");', 'app.disable("x-powered-by");\n        registerCurationEndpoint(app, vaultPath, logger);'],
    ]);
    break;
  default:
    throw new Error('UNKNOWN_RUNTIME');
}
