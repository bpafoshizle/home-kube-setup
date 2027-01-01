// Linux flock on an inherited open file description. The caller keeps that
// description open, so a crash releases the lock without a stale lease.
const {AsyncLocalStorage} = require('node:async_hooks');
const {spawn} = require('node:child_process');
const {constants} = require('node:fs');
const {open} = require('node:fs/promises');

const held = new AsyncLocalStorage();
const lockFile = '/write-coordination/vault.lock';

module.exports = async function withVaultWriteLock(operation) {
  if (held.getStore()?.active) return operation();
  const file = await open(lockFile, constants.O_RDWR | constants.O_NOFOLLOW);
  try {
    if (!(await file.stat()).isFile()) throw new Error('VAULT_LOCK_UNAVAILABLE');
    await new Promise((resolve, reject) => {
      const child = spawn('/usr/bin/flock', ['--exclusive', '--timeout', '10', '3'], {
        stdio: ['ignore', 'ignore', 'ignore', file.fd],
      });
      child.on('error', reject);
      child.on('exit', code => code === 0 ? resolve() : reject(new Error('VAULT_LOCK_UNAVAILABLE')));
    });
    const ownership = {active: true};
    try {
      return await held.run(ownership, operation);
    } finally {
      ownership.active = false;
    }
  } finally {
    await file.close();
  }
};
