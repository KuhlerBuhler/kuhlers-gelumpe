import { test } from 'node:test';
import assert from 'node:assert/strict';
import { nativeAccountStorage } from '../site/app/account-storage.mjs';

test('native credential adapter uses only fixed session commands', async () => {
  const calls = [];
  const record = {token: 'a'.repeat(64), api_base: 'https://morgenschiss.de/api/blechtribe', expires_at: '2027-01-01T00:00:00.000Z'};
  const storage = nativeAccountStorage({__TAURI__: {core: {invoke: async (...args) => { calls.push(args); return record; }}}});
  assert.deepEqual(await storage.load(), record);
  await storage.save(record);
  await storage.clear();
  assert.deepEqual(calls, [['account_session_read'], ['account_session_write', {session: record}], ['account_session_clear']]);
});
test('browser has no native credential adapter', () => {
  assert.equal(nativeAccountStorage({}), null);
});
test('credential vault failures propagate without plaintext fallback', async () => {
  const failure = new Error('secure_storage_unavailable');
  const storage = nativeAccountStorage({__TAURI__: {core: {invoke: async () => { throw failure; }}}});
  await assert.rejects(storage.load(), failure);
  await assert.rejects(storage.save({}), failure);
  await assert.rejects(storage.clear(), failure);
});
