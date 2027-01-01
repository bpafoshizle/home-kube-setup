import {createHash, timingSafeEqual} from 'node:crypto';
import {constants, readFileSync} from 'node:fs';
import {lstat, open} from 'node:fs/promises';
import {join} from 'node:path';
import express from '/app/node_modules/express/index.js';
import {vaultFs} from '/app/dist/src/vault-mcp/vault-operations/vault-filesystem.js';
import {couchAuthority} from './authority.mjs';
import withVaultWriteLock from './lock.cjs';

const limit = 96 * 1024;
const conditionalWrite = 'vault_write_note_if_revision';
const sha256 = (bytes) => createHash('sha256').update(bytes).digest('hex');
const textResult = (text, isError = false) => ({isError, content: [{type: 'text', text}]});
const report = (value) => textResult(JSON.stringify(value));
const tools = [
  {name: 'vault_list_notes', inputSchema: {type: 'object', properties: {}}},
  {name: 'vault_read_note', inputSchema: {type: 'object', properties: {path: {type: 'string'}}, required: ['path']}},
  {name: conditionalWrite, inputSchema: {type: 'object', additionalProperties: false,
    required: ['path', 'expected_sha256', 'content'],
    properties: {path: {type: 'string'}, expected_sha256: {type: ['string', 'null']}, content: {type: 'string'}}}},
];

function pathInScope(path, write) {
  if (typeof path !== 'string' || !path.endsWith('.md') || path.length > 500 ||
      /[\\:\x00-\x1f\x7f]/.test(path) || path.split('/').some(part => !part || part.startsWith('.'))) return false;
  if (path === 'index.md' || path === 'log.md') return true;
  if (path.startsWith('concepts/')) {
    return path.endsWith('/index.md') || !/(?:^|\/)(?:index|log|claude)\.md$/i.test(path);
  }
  return !write && (path.startsWith('Sources/By Date/') || path.startsWith('Sources/Clippings/') ||
    /^\d{4}-\d{2}-\d{2}(?:[ _-][^/]*)?\.md$/.test(path));
}

async function noteAt(vault, path) {
  const parts = path.split('/');
  let folder = vault;
  for (const part of parts.slice(0, -1)) {
    folder = join(folder, part);
    if (!(await lstat(folder)).isDirectory()) throw new Error('WRITE_SCOPE');
  }
  const target = join(folder, parts.at(-1));
  let file;
  try {
    file = await open(target, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
  } catch (error) {
    if (error.code === 'ENOENT') return undefined;
    throw error;
  }
  try {
    const info = await file.stat();
    if (!info.isFile() || info.nlink !== 1 || info.size > limit) throw new Error('NOTE_REFUSED');
    return await file.readFile();
  } finally {
    await file.close();
  }
}

async function call(vault, logger, getAuthority, name, args) {
  if (name === 'vault_list_notes') {
    return report((await vaultFs.listNotes({vaultPath: vault}, logger)).filter(path => pathInScope(path, false)));
  }
  if (!['vault_read_note', conditionalWrite].includes(name) || !pathInScope(args?.path, name === conditionalWrite)) {
    return textResult('OPERATION_REFUSED', true);
  }
  const authority = getAuthority();
  const path = args.path;
  if (name === 'vault_read_note') {
    const note = await authority.read(path);
    if (note.bytes === undefined) return textResult('note not found', true);
    return textResult(new TextDecoder('utf-8', {fatal: true, ignoreBOM: true}).decode(note.bytes));
  }
  return withVaultWriteLock(async () => {
    const {expected_sha256: expected, content} = args;
    if ((expected !== null && (typeof expected !== 'string' || !/^[0-9a-f]{64}$/.test(expected))) ||
        typeof content !== 'string' || Buffer.byteLength(content) > limit ||
        (expected === null && (path === 'index.md' || path === 'log.md'))) {
      return textResult('OPERATION_REFUSED', true);
    }
    const local = await noteAt(vault, path);
    const note = await authority.read(path);
    const current = note.bytes === undefined ? null : sha256(note.bytes);
    const materialized = local === undefined ? null : sha256(local);
    // A local change might not have been pushed; a remote change might not
    // have reached the filesystem. Refuse either disagreement. Holding the
    // local lock protects the first predicate until the remote CAS returns.
    if (current !== expected || materialized !== expected || !await authority.write(path, note, content)) {
      return report({status: 'conflict'});
    }
    const written = sha256(content);
    const observed = await authority.read(path);
    // Replication may introduce a separate revision branch. Never acknowledge
    // a write unless the published revision is readable and conflict-free.
    if (observed.bytes === undefined || sha256(observed.bytes) !== written) {
      return textResult('CURATION_OPERATION_UNCONFIRMED', true);
    }
    return report({status: 'written', sha256: written});
  });
}

export function registerCurationEndpoint(app, vault, logger) {
  const token = process.env.CURATION_MCP_TOKEN;
  if (!token) return;
  // This candidate has not qualified against a remotely committed revision
  // that LiveSync has not yet materialized. Do not serve it on a live vault.
  if (readFileSync(join(vault, '.curation-fixture'), 'utf8') !== 'disposable synthetic vault\n') {
    throw new Error('SYNTHETIC_VAULT_REQUIRED');
  }
  if (token.length < 32 || token === process.env.MCP_AUTH_TOKEN || process.env.READONLY_MODE !== 'false') {
    throw new Error('CURATION_ENDPOINT_CONFIGURATION_REFUSED');
  }
  let authority;
  const getAuthority = () => {
    if (authority) return authority;
    const settings = JSON.parse(readFileSync(process.env.CURATION_COUCH_SETTINGS, 'utf8'));
    if (settings.couchDB_URI !== 'http://db:5984' || settings.couchDB_DBNAME !== 'fixture') {
      throw new Error('SYNTHETIC_COUCHDB_REQUIRED');
    }
    authority = couchAuthority(settings);
    return authority;
  };
  const authorization = Buffer.from(`Bearer ${token}`);
  app.post('/mcp/curation', (req, res, next) => {
    const supplied = Buffer.from(req.get('authorization') ?? '');
    if (supplied.length !== authorization.length || !timingSafeEqual(supplied, authorization)) {
      res.sendStatus(401);
      return;
    }
    next();
  }, express.json({limit: '512kb'}), async (req, res) => {
    const {jsonrpc, id, method, params} = req.body ?? {};
    if (jsonrpc !== '2.0') return res.sendStatus(400);
    if (method === 'notifications/initialized' && id === undefined) return res.sendStatus(202);
    if (!['number', 'string'].includes(typeof id)) return res.sendStatus(400);
    const reply = result => res.json({jsonrpc: '2.0', id, result});
    switch (method) {
      case 'initialize':
        return reply({protocolVersion: '2025-03-26', capabilities: {tools: {}},
          serverInfo: {name: 'vault-cortex-curation', version: '1'}});
      case 'tools/list':
        return reply({tools});
      case 'tools/call':
        try {
          return reply(await call(vault, logger, getAuthority, params?.name, params?.arguments));
        } catch {
          return reply(textResult('CURATION_OPERATION_FAILED', true));
        }
      default:
        return res.json({jsonrpc: '2.0', id, error: {code: -32601, message: 'Method not found'}});
    }
  });
}
