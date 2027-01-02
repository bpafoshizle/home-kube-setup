import {chmod, lstat, unlink} from 'node:fs/promises';
import {createServer} from 'node:http';
import {couchAuthority} from './authority.mjs';
import withVaultWriteLock from './lock.cjs';
import {guardOperation} from './operations.mjs';
import {readMessage, socketPath} from './socket.mjs';

export async function startAuthorityBridge(vault, settings) {
  if (vault !== '/vault' || !settings.isConfigured || settings.resolveConflictsByNewerFile !== false ||
      settings.encrypt !== true || !settings.couchDB_USER || !settings.couchDB_PASSWORD || !settings.passphrase) {
    throw new Error('GUARDED_LIVESYNC_CONFIGURATION_REFUSED');
  }
  let authority;
  const server = createServer({requestTimeout: 15_000, headersTimeout: 10_000}, async (req, res) => {
    if (req.method !== 'POST' || req.url !== '/guard') {
      res.writeHead(404).end();
      return;
    }
    try {
      const {name, args} = await readMessage(req);
      const result = await guardOperation(vault, () => authority ??= couchAuthority(settings), name, args);
      res.writeHead(200, {'Content-Type': 'application/json'}).end(JSON.stringify(result));
    } catch {
      res.writeHead(503).end();
    }
  });
  // Serialize startup with the other writers and replace only a socket left
  // behind by a container restart in this same Pod.
  await withVaultWriteLock(async () => {
    const old = await lstat(socketPath).catch(error => {
      if (error.code !== 'ENOENT') throw error;
    });
    if (old) {
      if (!old.isSocket() || old.uid !== process.getuid()) throw new Error('GUARD_SOCKET_REFUSED');
      await unlink(socketPath);
    }
    await new Promise((resolve, reject) => {
      server.once('error', reject);
      server.listen(socketPath, () => {
        server.off('error', reject);
        resolve();
      });
    });
    try {
      await chmod(socketPath, 0o600);
    } catch (error) {
      server.close();
      throw error;
    }
  });
}
