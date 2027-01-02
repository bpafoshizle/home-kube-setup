import {timingSafeEqual} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {request} from 'node:http';
import {join} from 'node:path';
import express from '/app/node_modules/express/index.js';
import {vaultFs} from '/app/dist/src/vault-mcp/vault-operations/vault-filesystem.js';
import {conditionalWrite, guardOperation, pathInScope, report, textResult} from './operations.mjs';
import {readMessage, socketPath} from './socket.mjs';

const tools = [
  {name: 'vault_list_notes', inputSchema: {type: 'object', properties: {}}},
  {name: 'vault_read_note', inputSchema: {type: 'object', properties: {path: {type: 'string'}}, required: ['path']}},
  {name: conditionalWrite, inputSchema: {type: 'object', additionalProperties: false,
    required: ['path', 'expected_sha256', 'content'],
    properties: {path: {type: 'string'}, expected_sha256: {type: ['string', 'null']}, content: {type: 'string'}}}},
];

function callBridge(name, args) {
  const body = JSON.stringify({name, args});
  return new Promise((resolve, reject) => {
    const req = request({socketPath, method: 'POST', path: '/guard', agent: false,
      headers: {'Content-Length': Buffer.byteLength(body)}, signal: AbortSignal.timeout(40_000)}, res => {
      if (res.statusCode === 200) {
        readMessage(res).then(resolve, reject);
      } else {
        res.resume();
        reject(new Error('GUARD_BRIDGE_UNAVAILABLE'));
      }
    });
    req.on('error', reject);
    req.end(body);
  });
}

export function registerCurationEndpoint(app, vault, logger) {
  const token = process.env.CURATION_MCP_TOKEN;
  if (!token) return;
  const production = process.env.CURATION_GUARD_MODE === 'production';
  if (!production && readFileSync(join(vault, '.curation-fixture'), 'utf8') !== 'disposable synthetic vault\n') {
    throw new Error('SYNTHETIC_VAULT_REQUIRED');
  }
  if (token.length < 32 || token === process.env.MCP_AUTH_TOKEN || process.env.READONLY_MODE !== 'false') {
    throw new Error('CURATION_ENDPOINT_CONFIGURATION_REFUSED');
  }
  let authority;
  const operate = production ? callBridge : async (name, args) => {
    if (!authority) {
      const settings = JSON.parse(readFileSync(process.env.CURATION_COUCH_SETTINGS, 'utf8'));
      if (settings.couchDB_URI !== 'http://db:5984' || settings.couchDB_DBNAME !== 'fixture') {
        throw new Error('SYNTHETIC_COUCHDB_REQUIRED');
      }
      const {couchAuthority} = await import('./authority.mjs');
      authority ??= couchAuthority(settings);
    }
    return guardOperation(vault, () => authority, name, args);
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
      case 'curation/ready':
        try {
          return reply(await operate('curation/ready'));
        } catch {
          return reply({ready: false});
        }
      case 'tools/call':
        try {
          if (params?.name === 'vault_list_notes') {
            return reply(report((await vaultFs.listNotes({vaultPath: vault}, logger))
              .filter(path => pathInScope(path, false))));
          }
          if (!['vault_read_note', conditionalWrite].includes(params?.name)) {
            return reply(textResult('OPERATION_REFUSED', true));
          }
          return reply(await operate(params.name, params.arguments));
        } catch {
          return reply(textResult('CURATION_OPERATION_FAILED', true));
        }
      default:
        return res.json({jsonrpc: '2.0', id, error: {code: -32601, message: 'Method not found'}});
    }
  });
}
