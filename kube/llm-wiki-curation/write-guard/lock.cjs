// Linux flock on an inherited open file description. The caller keeps that
// description open, so a crash releases the lock without a stale lease.
const {AsyncLocalStorage} = require('node:async_hooks');
const {spawn} = require('node:child_process');
const {constants} = require('node:fs');
const {open, readFile} = require('node:fs/promises');

const held = new AsyncLocalStorage();
const lockFile = '/write-coordination/vault.lock';

module.exports = async function withVaultWriteLock(operation) {
  if (held.getStore()?.active) return operation();
  const mount = (await readFile('/proc/self/mountinfo', 'utf8')).split('\n').find(line =>
    line.split(' ')[4] === '/write-coordination');
  if (!mount || (process.env.CURATION_GUARD_MODE === 'production' &&
      mount.split(' - ')[1]?.split(' ')[0] !== 'tmpfs')) {
    throw new Error('VAULT_LOCK_MOUNT_UNAVAILABLE');
  }
  const file = await open(lockFile, constants.O_RDWR | constants.O_CREAT | constants.O_NOFOLLOW, 0o600);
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
