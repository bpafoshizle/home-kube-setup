export const socketPath = '/write-coordination/authority.sock';
export const messageLimit = 640 * 1024;

export async function readMessage(stream) {
  const chunks = [];
  let size = 0;
  for await (const chunk of stream) {
    size += chunk.length;
    if (size > messageLimit) throw new Error('GUARD_MESSAGE_TOO_LARGE');
    chunks.push(chunk);
  }
  return JSON.parse(Buffer.concat(chunks).toString('utf8'));
}
