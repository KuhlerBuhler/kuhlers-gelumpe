/**
 * The BLECH runtime's remote as a stand-in for the simulated device (src/device.mjs, its `execute`), for the unit tests and
 * the browser tests: it runs the stubs of src/remote.mjs (stub, messageStub, takeBack) by their first word and, like
 * tools/patch/script_remote.s in the frame hook, takes the command word from the mailbox, counts it at mailbox + 8 and keeps
 * what it would hand to the firmware in `got`. `taken` false: a runtime that never takes a word. No imports, so the page loads
 * it as it is.
 */
export const REMOTE = { mailbox: 0xc01f7fc0, message: 0xc01f7fa0, testMode: 0xc015b7f0, osWait: 0xc0000b78 };
const STUB = 0xe59f000c;
const MESSAGE_STUB = 0xe59f201c;
const TAKE_BACK = 0xe59f0018;
const MESSAGE = 3;

export function remoteRuntime({ taken = true } = {}) {
  const got = [];
  const execute = (addr, sim) => {
    const ram = (a, n) => { const at = sim.locate(a, n, "read"); return at.buf.subarray(at.offset, at.offset + n); };
    const word = a => { const b = ram(a, 4); return (b[0] | b[1] << 8 | b[2] << 16 | b[3] << 24) >>> 0; };
    const put = (a, v) => ram(a, 4).set([v & 0xff, v >>> 8 & 0xff, v >>> 16 & 0xff, v >>> 24 & 0xff]);
    const first = word(addr);
    if (first === STUB) put(word(addr + 20), word(addr + 24));
    else if (first === MESSAGE_STUB) {
      ram(word(addr + 36), 8).set(ram(addr + 40, 8));
      put(word(addr + 48), word(addr + 52));
    } else if (first === TAKE_BACK) {
      if (word(word(addr + 32)) === word(addr + 36)) put(word(addr + 32), 0);
      return true;
    } else return false;
    if (!taken) return true;
    const cmd = word(REMOTE.mailbox);
    got.push((cmd & 0xff) === MESSAGE ? { message: Array.from(ram(REMOTE.message, 5)) } : { word: cmd });
    put(REMOTE.mailbox, 0);
    put(REMOTE.mailbox + 8, word(REMOTE.mailbox + 8) + 1);
    return true;
  };
  return { got, execute };
}

/** `bytes` (a VSB) with the runtime's signature at `at`, as tools/patch/script_remote.s puts it; `full` the 1.3.8 runtime. */
export function signRemote(bytes, { at = 0xc0157b18, full = true } = {}) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
  const put = (addr, v) => view.setUint32(addr - 0xc0000000 + 0x100, v, true);
  put(at, 0x544d4552);
  put(at + 4, REMOTE.mailbox);
  if (full) {
    put(at + 8, 0x32544d52);
    put(at + 12, REMOTE.message);
    put(at + 16, REMOTE.testMode);
    put(at + 20, REMOTE.osWait);
  }
  return bytes;
}
