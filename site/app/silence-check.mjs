/**
 * Finds a MIDI port that is still listed but dead: the session on it hears nothing and nobody says the device is gone.
 * After `quiet` ms without any message the device search is asked, which every firmware answers; `limit` searches in a row
 * without an answer hand the session to `revive`. An operation on the line is waited for, never cut off, and nothing is asked
 * while an action holds a reservation or the page is hidden.
 *
 * `session` gives the session of a real device, or null. Returns the check; call it on a timer.
 */
export function createSilenceCheck({ session, revive, hidden = () => false, now = Date.now, quiet = 10_000, limit = 3 }) {
  let running = false;
  let asked = null;
  let misses = 0;
  const heard = s => now() - s.sender.heardAt < quiet;
  return async function check() {
    const s = session();
    if (s !== asked) { asked = s; misses = 0; }
    if (running || !s || hidden() || s.reserved) return;
    if (!s.sender.disconnected && heard(s)) { misses = 0; return; }
    running = true;
    try {
      if (!s.sender.disconnected) {
        const release = s.reserve({ wait: true });
        let answered;
        try { answered = await s.alive() || heard(s); } finally { release(); }
        if (session() !== s) return;
        if (answered) { misses = 0; return; }
        if (++misses < limit) return;
      }
      if (s.reserved || s.busy) return;
      misses = 0;
      await revive(s);
    } finally { running = false; }
  };
}
