# Blackfin DSP: load and idle skip

[Deutsche Version](blackfin.md) | English version

This page is the English edition of the section "Last des DSP und Leerlauf-Sprung" in [blackfin.md](blackfin.md). The
German page is the reference and carries the rest: start of the DSP, memory access and DMA, host port registers, RTOS
and ROM, and the two simulators.

## DSP load and idle skip

Measured on the worker alone with `tools/dsp/worker_load.py`: the emulator records a scene (every request to the worker
from reset), then the tool replays the recording without the ARM emulator and compares every answer. The window is 2 s
of model time after boot (96000 frames, 1032 million cycles). Scenes: **idle** (sequencer stopped) and **full** (16
parts playing, IFX on and MFX send on all parts), each for Hacktribe and stock 2.02. The SPORT input is `lcg`; with
silence the coupling does not boot. All numbers are emulator values on a Mac M5 under load, not device values.

**Where the DSP time goes (measured).** One sample every 4001 cycles in the window, sorted by `IPEND` and stack side:

| Scene | Interrupts | Polling tasks | Audio task | Cycles per instruction |
|---|---:|---:|---:|---:|
| Hacktribe idle | 1.65 % | 79.81 % | 18.54 % | 1.78 |
| Stock idle | 1.65 % | 79.82 % | 18.53 % | 1.78 |
| Hacktribe full | 5.79 % | 15.69 % | 78.52 % | 1.39 |
| Stock full | 5.78 % | 13.31 % | 80.91 % | 1.41 |

The polling tasks are the idle loop. Two tasks (stacks around `0x01E013xx` and `0x01E01Cxx`) ask the RTOS core for an
event (`0xFFA0B6F8`) and yield the CPU (`0xFFA0B94C`): task 1 in `0x01F0E8D2` to `0x01F0E8F0` via `0x01F0E7F4`, task 2 in
`0x01F0E6D2` to `0x01F0E75E`. One round through both is 497 instructions, 982 cycles and 215 memory accesses, no device
register; 27 rounds in a row took the same path. The audio work runs in its own task (stack `0xFF905000`, code
`0xFFA01300` to `0xFFA04Axx`), woken once per block; the SPORT ISR (IVG9) is short. The DSP program is the same in
stock and Hacktribe 2.02. The loop `0xFFA05104` to `0xFFA0516E` belongs to the wait at start (`0xFFA050FC`) and does not
run in operation.

**Idle skip in the QEMU worker (`tools/dsp/blackfin_hybrid.c.inc`).** The worker stops at the anchor `0x01F0E7F4` and
lets the GNU simulator run one round, logging the code bytes executed, every read with its value and every write. If
the round comes back to the anchor with the same CPU state, touched only RAM, no event changed PC or interrupt state,
and code and values read are unchanged, it is a fixed point: every further round would do the same until an event or
the host changes something. On later stops at the anchor with the same state, the same values read and the same code,
the worker writes the round's final values and advances clock, `CYCLES`, events and instruction counter by whole
rounds, up to the next event or the end of the request. Then QEMU continues. The GNU worker is unchanged and stays the
reference.

- The compared state holds data and pointer registers, the address registers (I, M, B, L), both accumulators, the loop
  registers, `ASTAT`, both stack pointers, `SEQSTAT`, `SYSCFG`, `RETS`, PC and the interrupt controller state.
- Left out are `CYCLES`/`CYCLES2` and the return registers `RETI`, `RETX`, `RETN`, `RETE`: they change with every audio
  block and the round does not use them. If a round does use them (register move, `RTI`, `RTX`, `RTN`, `RTE`,
  `EXCPT`), the proof does not hold.
- The proof also ends at a device register, a DMA access, more than 2048 instructions or 512 accesses. After three
  failed proofs with no event in between, the worker stops halting at the anchor for a growing number of cycles.
- `BLECH_IDLE_ANCHOR=ADDRESS` moves the anchor, `0` turns the skip off. Without the device model (function comparison)
  and with a memory watch window set it is off.
- `BLECH_HYBRID_STATS=PREFIX` writes skips, skipped cycles, proofs begun and kept, and the reasons proofs ended.

**Result (measured).** Every answer of the replay is the same with and without the skip, and the GNU worker gives the
same answers. Factor = wall time of the advance requests in the window against 2 s real time, smallest value of the
runs:

| Scene | Skipped cycles | QEMU without skip | QEMU with skip | GNU |
|---|---:|---:|---:|---:|
| Hacktribe idle | 49.73 % | 2.29 | 2.00 | 21.46 |
| Stock idle | 49.73 % | 2.34 | 2.04 | 22.13 |
| Hacktribe full | 1.98 % | 10.02 | 11.25 | 50.69 |
| Stock full | 0.40 % | 9.89 | 12.56 | not measured |

In the idle pattern the skip saves about 13 % of wall time, although it skips half of the cycles. In the full pattern it
hardly applies: the ARM advances the DSP there in steps of 327 cycles on average, and a proof only begins when more than
1024 cycles are left in the request. Wall times in the full pattern vary a lot: the same worker with the same recording
took 9.9 to 23.4 at similar load. In alternating pairs (old, new, new, old) the means were 19.9 without and 21.4 with
skip (Hacktribe) and 21.3 and 21.1 (stock). A difference between old and new is not measurable this way. Where the
spread comes from is unchecked (guess: which cores host and worker run on).

**What costs the worker time (measured, conclusions derived).**

- QEMU already runs the idle loop cheaply, so wall time drops much less than the cycle count.
- In the full pattern the ARM sends 3.16 million advance requests in the window instead of 48,000, on average 327
  instead of 21,500 cycles long. A process profile (`sample`) shows the worker waiting for the next request about half
  of the time there (54 % without skip, 47 % with), the rest is computing. Derived: the factor in the full pattern
  depends first on the number of requests and their round trips, then on computing.
- In idle QEMU hands 2.31 million insns to the GNU simulator (start and window, Hacktribe). 1.66 million are device
  accesses: memory DMA start (`0xFFA01864` to `0xFFA01890`, 1 read and 6 writes from `0xFFC00F00`), polling its status
  (`0xFFA0169E`, `0xFFC00F28`), DMA channels and the host port status. 180,000 are reads of `CYCLES` and `CYCLES2` in the ISR,
  the rest are insns of the interrupt controller (`RAISE`, `EXCPT`, `RTI`, `STI` with a pending interrupt). The process
  profile puts the hand-overs at about 9 % of wall time, events (mostly DMA) at about 23 %.

**Device accesses in QEMU (state in the code).** DMA registers (read and write), host port registers (read) and `Rn = CYCLES`
or `CYCLES2` run in QEMU. The GNU simulator first moves time to the start of the insn, calls the same device function as a
hand-over would and gives QEMU the new cycle budget, since a DMA start schedules an event. An access that takes an interrupt
aborts the worker. `BLECH_QEMU_MMR=0` turns it off. Result (measured): hand-overs in idle 2.31 to 0.46 million, every answer
of the four replays equals the recording. At load 4 to 16 the wall time was not measurably better (pairs old, new, new, old;
full, smallest value 11.2 old against 10.8 new, within the noise).

Checks: `tools/emu/test_blackfin_clock.py` (`IdleSkip`, a generated loop compared with and without skip;
`DeviceFastPath`, memory DMA and `CYCLES` with and without the fast path),
`tools/dsp/qemu_worker_tests.sh alle`, `qemu_compare.py` (functions, fuzz, 10000 blocks per firmware).
Source: measurement 2026-12-03/dsp-worker-last.
