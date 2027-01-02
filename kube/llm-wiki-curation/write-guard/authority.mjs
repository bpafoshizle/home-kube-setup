import {DirectFileManipulator} from '@vrtmrz/livesync-commonlib';
import {setGlobalLogFunction} from 'octagonal-wheels/common/logger';

const maxBytes = 96 * 1024;

// The SDK comes from this image's isolated dependency tree. Its diagnostic
// messages can include note identifiers; the Cortex endpoint reports fixed codes.
setGlobalLogFunction(() => {});

export function couchAuthority(settings, {transport = fetch} = {}) {
  const database = new DirectFileManipulator({
    url: settings.couchDB_URI,
    username: settings.couchDB_USER,
    password: settings.couchDB_PASSWORD,
    database: settings.couchDB_DBNAME,
    passphrase: settings.encrypt ? settings.passphrase : undefined,
    obfuscatePassphrase: settings.usePathObfuscation ? settings.passphrase : undefined,
    idDerivationVersion: settings.idDerivationVersion,
    idDerivationKey: settings.idDerivationKey,
    encryptInternalMetadata: settings.encryptInternalMetadata,
    useDynamicIterationCount: settings.useDynamicIterationCount,
    customChunkSize: settings.customChunkSize,
    minimumChunkSize: settings.minimumChunkSize,
    hashAlg: settings.hashAlg,
    useEden: settings.useEden,
    maxChunksInEden: settings.maxChunksInEden,
    maxTotalLengthInEden: settings.maxTotalLengthInEden,
    maxAgeInEden: settings.maxAgeInEden,
    enableChunkSplitterV2: settings.enableChunkSplitterV2,
    chunkSplitterVersion: settings.chunkSplitterVersion,
    enableCompression: settings.enableCompression,
    handleFilenameCaseSensitive: settings.handleFilenameCaseSensitive,
    pathNormalizationVersion: settings.pathNormalizationVersion,
    E2EEAlgorithm: settings.E2EEAlgorithm,
  }, {
    fetch: (url, options) => transport(url, {...options, redirect: 'error', signal: AbortSignal.timeout(8_000)}),
  });

  return {
    async ready() {
      await database.ready.promise;
    },
    async read(path) {
      await database.ready.promise;
      const id = await database.path2id(path);
      let meta;
      try {
        meta = await database.liveSyncLocalDB.localDatabase.get(id, {conflicts: true});
      } catch (error) {
        if (error.status !== 404 || error.name !== 'not_found') throw error;
        // A deletion or a conflicted tombstone is not an empty create slot.
        try {
          const leaves = await database.liveSyncLocalDB.localDatabase.get(id, {open_revs: 'all'});
          if (!Array.isArray(leaves) || leaves.length) throw new Error('REMOTE_REVISION_REFUSED');
        } catch (leavesError) {
          if (leavesError.status !== 404 || leavesError.name !== 'not_found' ||
              leavesError.reason !== 'missing') throw leavesError;
        }
        return {id};
      }
      if (meta.deleted || meta._deleted || meta._conflicts?.length ||
          !['plain', 'newnote'].includes(meta.type) || typeof meta.size !== 'number' ||
          meta.size > maxBytes || typeof meta._rev !== 'string') throw new Error('REMOTE_REVISION_REFUSED');
      const entry = await database.getByMeta(meta);
      if (!Array.isArray(entry?.data) || !entry.data.every(part => typeof part === 'string')) {
        throw new Error('REMOTE_CONTENT_REFUSED');
      }
      const bytes = Buffer.from(entry.data.join(''), 'utf8');
      if (bytes.length > maxBytes) throw new Error('REMOTE_CONTENT_REFUSED');
      return {id, bytes, revision: meta._rev, created: meta.ctime};
    },
    async write(path, base, content) {
      await database.ready.promise;
      const now = Date.now();
      const note = {
        _id: base.id, path, ctime: base.created ?? now, mtime: now,
        size: Buffer.byteLength(content), data: new Blob([content], {type: 'text/plain'}),
        type: 'plain', datatype: 'plain', children: [], eden: {},
      };
      // The normal SDK put re-reads the latest revision and can force a new
      // branch. This separate API passes the observed revision to a standard
      // CouchDB PUT and returns false on HTTP 409.
      return !!(await database.liveSyncLocalDB.putDBEntryWithLiveBaseRevision(note, base.revision));
    },
  };
}
