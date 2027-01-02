export function nativeAccountStorage(scope = globalThis) {
  const core = scope.__TAURI__?.core;
  if (typeof core?.invoke !== 'function') return null;
  return {
    load: () => core.invoke('account_session_read'),
    save: session => core.invoke('account_session_write', {session}),
    clear: () => core.invoke('account_session_clear'),
  };
}
