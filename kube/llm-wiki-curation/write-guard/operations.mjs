import {createHash} from 'node:crypto';
import {constants} from 'node:fs';
import {lstat, open} from 'node:fs/promises';
import {join} from 'node:path';
import withVaultWriteLock from './lock.cjs';

const limit = 96 * 1024;
export const conditionalWrite = 'vault_write_note_if_revision';
const sha256 = (bytes) => createHash('sha256').update(bytes).digest('hex');
export const textResult = (text, isError = false) => ({isError, content: [{type: 'text', text}]});
export const report = (value) => textResult(JSON.stringify(value));

export function pathInScope(path, write) {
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
  let file;
  try {
    file = await open(join(folder, parts.at(-1)), constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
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

export async function guardOperation(vault, getAuthority, name, args) {
  if (name === 'curation/ready') {
    await withVaultWriteLock(async () => getAuthority().ready());
    return {ready: true};
  }
  if (!['vault_read_note', conditionalWrite].includes(name) || !pathInScope(args?.path, name === conditionalWrite)) {
    return textResult('OPERATION_REFUSED', true);
  }
  const path = args.path;
  if (name === 'vault_read_note') {
    const note = await getAuthority().read(path);
    if (note.bytes === undefined) return textResult('note not found', true);
    return textResult(new TextDecoder('utf-8', {fatal: true, ignoreBOM: true}).decode(note.bytes));
  }
  const {expected_sha256: expected, content} = args;
  if ((expected !== null && (typeof expected !== 'string' || !/^[0-9a-f]{64}$/.test(expected))) ||
      typeof content !== 'string' || Buffer.byteLength(content) > limit ||
      (expected === null && (path === 'index.md' || path === 'log.md'))) {
    return textResult('OPERATION_REFUSED', true);
  }
  return withVaultWriteLock(async () => {
    const authority = getAuthority();
    const local = await noteAt(vault, path);
    const note = await authority.read(path);
    const current = note.bytes === undefined ? null : sha256(note.bytes);
    const materialized = local === undefined ? null : sha256(local);
    // Compare both views before issuing the authoritative remote CAS.
    if (current !== expected || materialized !== expected || !await authority.write(path, note, content)) {
      return report({status: 'conflict'});
    }
    const written = sha256(content);
    const observed = await authority.read(path);
    if (observed.bytes === undefined || sha256(observed.bytes) !== written) {
      return textResult('CURATION_OPERATION_UNCONFIRMED', true);
    }
    return report({status: 'written', sha256: written});
  });
}
