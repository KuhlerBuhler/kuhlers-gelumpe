/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "blackfin_hybrid.h"

void blech_hybrid_attach (SIM_DESC, const struct blech_qemu_ops *);
bool blech_hybrid_cec (int, uint32_t, uint32_t *);
bool blech_cec_fast (SIM_CPU *, int, bu32, bu32 *);
extern SIM_CPU *blech_dsp32_cpu;

static const struct blech_qemu_ops *blech_qemu;
static bool blech_hybrid_gnu_next;
static SIM_CPU *blech_hybrid_cpu;
static uint64_t blech_hybrid_stats[4]; /* QEMU runs, QEMU cycles, GNU steps, delegations */
static int64_t blech_hybrid_budget;   /* cycle budget of the QEMU run, from its start or the last device access */
static int64_t blech_hybrid_next;     /* cycles from then to the next event */
static uint64_t blech_hybrid_fast[2]; /* device accesses, CYCLES reads done by QEMU */

/* Idle skip.  Korg's DSP program never sleeps: with nothing to do, two
   tasks ask the RTOS for an event and yield to each other, round after
   round; each round passes 0x01F0E7F4 once.  QEMU stops at that address.
   The GNU simulator then runs one round by itself and logs the code it ran
   and every load and store.  A round that comes back to the stop with the
   CPU and the CEC as it began, touched nothing but RAM, saw no event that
   changed the PC or the CEC and left every value it loaded in place is a
   fixed point: until an event or the host changes something, each further
   round repeats it.  At a later
   stop with the same CPU and CEC state, the same loaded values and the same
   code, the engine writes the round's stores and moves the clock over whole
   rounds up to the next event instead of running them.  */
#define BLECH_IDLE_ANCHOR 0x01F0E7F4u
#define BLECH_IDLE_ACCESSES 512
#define BLECH_IDLE_RANGES 64
#define BLECH_IDLE_CODE 2048
#define BLECH_IDLE_INSNS 2048
#define BLECH_IDLE_WORDS 55

void blech_cec_state (SIM_CPU *, bu32 *);
static bool blech_idle_watched (void);

static struct
{
  bu32 base, length;
  unsigned char *host;
} blech_idle_ram[16];
static unsigned blech_idle_rams;

static struct
{
  bu32 anchor;                  /* where a round begins, 0: off */
  bool looked;
  bool arrived;                 /* at the anchor, not decided yet */
  bool proving;                 /* the GNU simulator runs a round and logs it */
  bool proven;
  unsigned broken;              /* why the round under proof is no fixed point, 0: it may be one */
  bu32 state[BLECH_IDLE_WORDS]; /* CPU and CEC at the anchor */
  bu64 began;                   /* clock at the start of the round under proof */
  bu32 budget;                  /* insn budget then */
  bu32 period, insns, last;     /* cycles and insns of a round, its last insn */
  unsigned count, ranges, bytes, misses;
  bu64 quiet;                   /* no stop at the anchor before this time */
  struct
  {
    bu32 address;
    unsigned char value[4], length, write, input;
  } log[BLECH_IDLE_ACCESSES];
  struct
  {
    bu32 begin, end;
    unsigned at;
  } range[BLECH_IDLE_RANGES];
  unsigned char code[BLECH_IDLE_CODE];
} blech_idle;
static uint64_t blech_idle_stats[4]; /* skips, skipped cycles, proofs begun, proofs kept */
/* Why a proof ended without a fixed point, and the address of the last case.  */
enum
{
  BLECH_IDLE_DEVICE = 1,        /* a load or store outside RAM, or by DMA */
  BLECH_IDLE_FULL,              /* more loads and stores, code or insns than the tables hold */
  BLECH_IDLE_HIDDEN,            /* the round uses a register the comparison leaves out */
  BLECH_IDLE_EVENT,             /* an event, the IDLE state or the end of the request came first */
  BLECH_IDLE_CHANGED,           /* a loaded value or the code is another one after the round */
  BLECH_IDLE_REASONS
};
static uint64_t blech_idle_ended[BLECH_IDLE_REASONS];
static bu32 blech_idle_where[BLECH_IDLE_REASONS];

static void
blech_idle_break (unsigned reason, bu32 address)
{
  if (!blech_idle.proving)
    return;
  blech_idle.broken = reason;
  blech_idle.proving = false;
  ++blech_idle_ended[reason];
  blech_idle_where[reason] = address;
  /* An event says nothing about the round: the next stop tries again.  A
     round that is no fixed point by itself is work, not idling: stop at the
     anchor less and less often.  */
  if (reason != BLECH_IDLE_EVENT && ++blech_idle.misses >= 3)
    blech_idle.quiet = blech_clock.cycles + ((bu64) 1 << (15 + (blech_idle.misses < 11 ? blech_idle.misses : 11)));
}

static unsigned char *
blech_idle_host (bu32 address, unsigned length)
{
  unsigned i;

  for (i = 0; i < blech_idle_rams; ++i)
    {
      bu32 offset = address - blech_idle_ram[i].base;

      if (offset < blech_idle_ram[i].length && length <= blech_idle_ram[i].length - offset)
        return blech_idle_ram[i].host + offset;
    }
  return NULL;
}

/* Everything an insn can read besides memory.  Left out: CYCLES, and the
   return addresses of the event levels (RETI, RETX, RETN, RETE), which hold
   whatever the last interrupt left; blech_idle_fetch ends the proof of a
   round that uses one of them.  */
static void
blech_idle_state (SIM_CPU *cpu, bu32 *w)
{
  unsigned i, n = 0;

  for (i = 0; i < 16; ++i)
    w[n++] = BFIN_CPU_STATE.dpregs[i];
  for (i = 0; i < 4; ++i)
    {
      w[n++] = IREG (i);
      w[n++] = MREG (i);
      w[n++] = BREG (i);
      w[n++] = LREG (i);
    }
  for (i = 0; i < 2; ++i)
    {
      w[n++] = AXREG (i) & 0xff;
      w[n++] = AWREG (i);
      w[n++] = LCREG (i);
      w[n++] = LTREG (i);
      w[n++] = LBREG (i);
    }
  w[n++] = ASTAT;
  w[n++] = KSPREG;
  w[n++] = USPREG;
  w[n++] = SEQSTATREG;
  w[n++] = SYSCFGREG;
  w[n++] = RETSREG;
  w[n++] = PCREG;
  blech_cec_state (cpu, w + n);
}

/* A load or store of the round under proof (blech_bfin_memory_access).  A
   load of bytes the round stored before is no input.  */
static void
blech_idle_note (unsigned kind, bu32 address, unsigned length)
{
  unsigned char *host = length <= 4 ? blech_idle_host (address, length) : NULL;
  unsigned i, n = blech_idle.count;

  if (kind >= 2)
    {
      blech_idle_break (BLECH_IDLE_EVENT, address);   /* DMA: a device moves memory in an event */
      return;
    }
  if (!host || n == BLECH_IDLE_ACCESSES)
    {
      blech_idle_break (host ? BLECH_IDLE_FULL : BLECH_IDLE_DEVICE, address);
      return;
    }
  blech_idle.log[n].address = address;
  blech_idle.log[n].length = length;
  blech_idle.log[n].write = kind == 1;
  blech_idle.log[n].input = kind == 0;
  memcpy (blech_idle.log[n].value, host, length);
  for (i = 0; kind == 0 && i < n; ++i)
    if (blech_idle.log[i].write && blech_idle.log[i].address <= address
        && address - blech_idle.log[i].address + length <= blech_idle.log[i].length)
      blech_idle.log[n].input = 0;
  ++blech_idle.count;
}

/* CYCLES, CYCLES2 (group 6) and RETI, RETX, RETN, RETE, EMUDAT (group 7).  */
static bool
blech_idle_hidden (unsigned group, unsigned reg)
{
  return (group == 6 && reg >= 6) || (group == 7 && reg >= 3);
}

/* The insn the GNU simulator runs next in the round under proof: its bytes
   are an input too.  A round that uses a register the comparison leaves out
   is no fixed point: a move from or to one (0011 dst-group src-group dst
   src), a push or a pop (0000 0001 0 W group reg), a return from an event
   (RTI, RTX, RTN, RTE: 0x0011 to 0x0014) or EXCPT (0x00A0 to 0x00AF), which
   sets RETX.  */
static void
blech_idle_fetch (SIM_CPU *cpu)
{
  bu32 pc = PCREG;
  unsigned char *host = blech_idle_host (pc, 8);
  unsigned i, last = blech_idle.ranges - 1, iw;

  if (!host || blech_idle.budget - blech_guard.left > BLECH_IDLE_INSNS)
    {
      blech_idle_break (host ? BLECH_IDLE_FULL : BLECH_IDLE_DEVICE, pc);
      return;
    }
  iw = host[0] | host[1] << 8;
  if ((iw & 0xF000) == 0x3000
      ? (blech_idle_hidden ((iw >> 6) & 7, iw & 7) || blech_idle_hidden ((iw >> 9) & 7, (iw >> 3) & 7))
      : (((iw & 0xFF80) == 0x0100 && blech_idle_hidden ((iw >> 3) & 7, iw & 7))
         || (iw >= 0x0011 && iw <= 0x0014) || (iw & 0xFFF0) == 0x00A0))
    {
      blech_idle_break (BLECH_IDLE_HIDDEN, pc);
      return;
    }
  for (i = 0; i < blech_idle.ranges; ++i)
    if (pc >= blech_idle.range[i].begin && pc + 8 <= blech_idle.range[i].end)
      return;
  if (blech_idle.ranges && pc >= blech_idle.range[last].begin && pc <= blech_idle.range[last].end)
    {
      unsigned have = blech_idle.range[last].end - pc;

      if (blech_idle.bytes + 8 - have > BLECH_IDLE_CODE)
        {
          blech_idle_break (BLECH_IDLE_FULL, pc);
          return;
        }
      memcpy (blech_idle.code + blech_idle.bytes, host + have, 8 - have);
      blech_idle.bytes += 8 - have;
      blech_idle.range[last].end = pc + 8;
      return;
    }
  if (blech_idle.ranges == BLECH_IDLE_RANGES || blech_idle.bytes + 8 > BLECH_IDLE_CODE)
    {
      blech_idle_break (BLECH_IDLE_FULL, pc);
      return;
    }
  blech_idle.range[blech_idle.ranges].begin = pc;
  blech_idle.range[blech_idle.ranges].end = pc + 8;
  blech_idle.range[blech_idle.ranges].at = blech_idle.bytes;
  memcpy (blech_idle.code + blech_idle.bytes, host, 8);
  blech_idle.bytes += 8;
  ++blech_idle.ranges;
}

/* The loaded values and the code of the round as they are now; *where gets
   the address of the first one that changed.  */
static bool
blech_idle_inputs (bu32 *where)
{
  unsigned i;

  for (i = 0; i < blech_idle.count; ++i)
    if (blech_idle.log[i].input
        && memcmp (blech_idle_host (blech_idle.log[i].address, blech_idle.log[i].length),
                   blech_idle.log[i].value, blech_idle.log[i].length))
      {
        *where = blech_idle.log[i].address;
        return false;
      }
  for (i = 0; i < blech_idle.ranges; ++i)
    if (memcmp (blech_idle_host (blech_idle.range[i].begin, 8), blech_idle.code + blech_idle.range[i].at,
                blech_idle.range[i].end - blech_idle.range[i].begin))
      {
        *where = blech_idle.range[i].begin;
        return false;
      }
  return true;
}

static void
blech_idle_begin (SIM_CPU *cpu)
{
  blech_idle.proving = true;
  blech_idle.proven = false;
  blech_idle.broken = 0;
  blech_idle.count = blech_idle.ranges = blech_idle.bytes = 0;
  blech_idle_state (cpu, blech_idle.state);
  blech_idle.began = blech_clock.cycles;
  blech_idle.budget = blech_guard.left;
  ++blech_idle_stats[2];
}

/* At the anchor again in the round under proof.  With another CPU state
   than at its start the round goes on (tasks that share the loop pass the
   anchor in turn) until the insn limit ends it.  Returns whether the proof
   is over.  */
static bool
blech_idle_end (SIM_CPU *cpu)
{
  bu32 state[BLECH_IDLE_WORDS], where;
  unsigned i;

  blech_idle_state (cpu, state);
  if (memcmp (state, blech_idle.state, sizeof state))
    return false;
  if (!blech_idle_inputs (&where))
    {
      blech_idle_break (BLECH_IDLE_CHANGED, where);
      return true;
    }
  blech_idle.proving = false;
  /* What the round leaves in memory: the last value of each store.  */
  for (i = 0; i < blech_idle.count; ++i)
    if (blech_idle.log[i].write)
      memcpy (blech_idle.log[i].value, blech_idle_host (blech_idle.log[i].address, blech_idle.log[i].length),
              blech_idle.log[i].length);
  blech_idle.proven = true;
  blech_idle.period = blech_clock.cycles - blech_idle.began;
  blech_idle.insns = blech_idle.budget - blech_guard.left;
  blech_idle.last = blech_guard.last;
  blech_idle.misses = 0;
  ++blech_idle_stats[3];
  return true;
}

/* At the anchor with `budget` cycles to the next event or the end of the
   request: the cycles of the whole rounds passed over, 0 for none.  A state
   that is not the proven one starts a new proof.  */
static bu32
blech_idle_skip (SIM_CPU *cpu, int64_t budget)
{
  bu32 state[BLECH_IDLE_WORDS], where;
  uint64_t rounds;
  unsigned i;

  if (blech_idle_watched ())
    return 0;
  blech_idle_state (cpu, state);
  if (!blech_idle.proven || memcmp (state, blech_idle.state, sizeof state) || !blech_idle_inputs (&where))
    {
      /* A proof needs a whole round inside this request (the last round's
         length as the guess, 1024 cycles before the first).  */
      if (blech_clock.left > (blech_idle.period ? blech_idle.period : 1024))
        blech_idle_begin (cpu);
      return 0;
    }
  /* Whole rounds only, and the request's insn budget ends in a round that runs.  */
  rounds = budget / blech_idle.period;
  if (rounds * blech_idle.insns >= blech_guard.left)
    rounds = blech_guard.left ? (blech_guard.left - 1) / blech_idle.insns : 0;
  if (!rounds)
    return 0;
  for (i = 0; i < blech_idle.count; ++i)
    if (blech_idle.log[i].write)
      {
        unsigned char *host = blech_idle_host (blech_idle.log[i].address, blech_idle.log[i].length);

        if (memcmp (host, blech_idle.log[i].value, blech_idle.log[i].length))
          {
            memcpy (host, blech_idle.log[i].value, blech_idle.log[i].length);
            blech_qemu->written (blech_idle.log[i].address, blech_idle.log[i].length);
          }
      }
  blech_guard.left -= rounds * blech_idle.insns;
  blech_guard.last = blech_idle.last;
  ++blech_idle_stats[0];
  blech_idle_stats[1] += rounds * blech_idle.period;
  return rounds * blech_idle.period;
}

/* BLECH_IDLE_ANCHOR=ADDRESS moves the anchor, 0 turns the skip off.  */
static void
blech_idle_enter (SIM_DESC sd)
{
  if (!blech_idle.looked)
    {
      const char *text = getenv ("BLECH_IDLE_ANCHOR");

      blech_idle.looked = true;
      blech_idle.anchor = text ? strtoul (text, NULL, 0) : BLECH_IDLE_ANCHOR;
      if (STATE_ENVIRONMENT (sd) != OPERATING_ENVIRONMENT)
        blech_idle.anchor = 0;
    }
  blech_idle.arrived = blech_idle.proving = false;
}

/* Whether the next QEMU run stops at the anchor: not during the back-off
   after rounds that were no fixed points (a clock set back by a new program
   ends it too).  QEMU translates the stop into its code, so this changes
   seldom.  */
static bool
blech_idle_stops (void)
{
  return blech_idle.anchor
         && (blech_clock.cycles >= blech_idle.quiet || blech_idle.quiet - blech_clock.cycles > ((bu64) 1 << 26));
}

/* BLECH_HYBRID_STATS=PREFIX writes PREFIX.<pid> on every run request; the
   worker is terminated, not exited, so atexit would never run.  */
static void
blech_hybrid_report (void)
{
  static const char *prefix;
  static bool looked;
  char path[512];
  FILE *file;

  if (!looked)
    {
      prefix = getenv ("BLECH_HYBRID_STATS");
      looked = true;
    }
  if (!prefix)
    return;
  snprintf (path, sizeof path, "%s.%ld", prefix, (long) getpid ());
  file = fopen (path, "w");
  if (!file)
    return;
  fprintf (file, "%llu QEMU runs, %llu QEMU cycles, %llu GNU steps, %llu delegations\n",
           (unsigned long long) blech_hybrid_stats[0], (unsigned long long) blech_hybrid_stats[1],
           (unsigned long long) blech_hybrid_stats[2], (unsigned long long) blech_hybrid_stats[3]);
  fprintf (file, "%llu device accesses and %llu CYCLES reads in QEMU\n",
           (unsigned long long) blech_hybrid_fast[0], (unsigned long long) blech_hybrid_fast[1]);
  fprintf (file, "%llu idle skips, %llu cycles skipped, %llu proofs begun, %llu proofs kept\n",
           (unsigned long long) blech_idle_stats[0], (unsigned long long) blech_idle_stats[1],
           (unsigned long long) blech_idle_stats[2], (unsigned long long) blech_idle_stats[3]);
  fprintf (file, "proofs ended by: device %llu (%#x), full %llu (%#x), hidden register %llu (%#x), "
           "event %llu (%#x), changed %llu (%#x)\n",
           (unsigned long long) blech_idle_ended[BLECH_IDLE_DEVICE], blech_idle_where[BLECH_IDLE_DEVICE],
           (unsigned long long) blech_idle_ended[BLECH_IDLE_FULL], blech_idle_where[BLECH_IDLE_FULL],
           (unsigned long long) blech_idle_ended[BLECH_IDLE_HIDDEN], blech_idle_where[BLECH_IDLE_HIDDEN],
           (unsigned long long) blech_idle_ended[BLECH_IDLE_EVENT], blech_idle_where[BLECH_IDLE_EVENT],
           (unsigned long long) blech_idle_ended[BLECH_IDLE_CHANGED], blech_idle_where[BLECH_IDLE_CHANGED]);
  fclose (file);
}

void
blech_hybrid_attach (SIM_DESC sd, const struct blech_qemu_ops *ops)
{
  sim_core_mapping *first = STATE_CORE (sd)->common.map[read_map].first;
  sim_core_mapping *map, *earlier;

  blech_qemu = ops;
  blech_hybrid_cpu = STATE_CPU (sd, 0);
  blech_dsp32_cpu = blech_hybrid_cpu;
  blech_idle_rams = 0;
  for (map = first; map; map = map->next)
    {
      /* The GNU core uses the first mapping that holds an address.  */
      for (earlier = first; earlier != map; earlier = earlier->next)
        if (earlier->base <= map->bound && map->base <= earlier->bound)
          break;
      if (earlier == map && map->buffer && !map->device
          && (map->mask & 0xFFFFFFFF) == 0xFFFFFFFF && map->base < 0xFFC00000
          && (map->bound < 0xEF000000 || map->base >= 0xF0000000))
        {
          ops->map (map->base, map->nr_bytes, map->buffer);
          if (blech_idle_rams < ARRAY_SIZE (blech_idle_ram))
            {
              blech_idle_ram[blech_idle_rams].base = map->base;
              blech_idle_ram[blech_idle_rams].length = map->nr_bytes;
              blech_idle_ram[blech_idle_rams++].host = map->buffer;
            }
        }
    }
}

/* Device registers from QEMU.  QEMU hands most MMR accesses to the GNU
   simulator: the run ends before the insn and GNU runs it.  The hot ones
   (memory DMA set up and polled per audio block, DMA status, the host port
   status) QEMU makes itself through blech_hybrid_io: the GNU side first
   moves time to the start of the insn, as the run would have when it ended
   there, then calls the same device function as GNU's own access would,
   and tells QEMU the new cycle budget, as a device may schedule an event
   (a DMA start does).  Only registers whose handlers neither depend on the
   insn nor take an interrupt pass the check here; the IPEND check after
   the access proves the second for every access.  */

bool blech_hybrid_io (int, uint32_t, unsigned, uint32_t *, int32_t *, uint32_t);
uint32_t blech_hybrid_cycles (int, int32_t, uint32_t);

/* DMA channel and memory DMA registers (bfin_dma_io_read_buffer and
   _write_buffer: 16 or 32 bits, aligned, any named register) and reads of
   the host port registers (hostdp_read).  */
static bool
blech_hybrid_fast_mmr (int write, bu32 address, unsigned size)
{
  static const bu32 named = 1u << 0x00 | 1u << 0x01 | 1u << 0x02 | 1u << 0x04 | 1u << 0x05 | 1u << 0x06
                            | 1u << 0x07 | 1u << 0x08 | 1u << 0x09 | 1u << 0x0A | 1u << 0x0B | 1u << 0x0C
                            | 1u << 0x0E;

  if ((size != 2 && size != 4) || (address & (size - 1)))
    return false;
  if (address >= 0xFFC00C00u && address < 0xFFC01000u)
    return (named >> ((address & 0x3F) >> 2)) & 1 && !(address & 2);
  return !write && (address == 0xFFC03400u || address == 0xFFC03404u || address == 0xFFC03408u);
}

/* The cycles of the run before the insn now in QEMU (`cycles`: the run's
   budget left after its cost).  */
static bu32
blech_hybrid_before (int32_t cycles, uint32_t cost)
{
  return blech_hybrid_budget - ((int64_t) cycles + cost);
}

bool
blech_hybrid_io (int write, uint32_t address, unsigned size, uint32_t *value, int32_t *cycles, uint32_t cost)
{
  SIM_CPU *cpu = blech_hybrid_cpu;
  SIM_DESC sd = CPU_STATE (cpu);
  sim_events *events = STATE_EVENTS (sd);
  bu32 before[6], after[6], used;
  unsigned char buffer[4];
  int64_t next, budget;

  if (STATE_ENVIRONMENT (sd) != OPERATING_ENVIRONMENT || !blech_hybrid_fast_mmr (write, address, size)
      || blech_idle_watched () || !cec_is_supervisor_mode (cpu))
    return false;
  /* What the end of the run would have done (blech_hybrid_engine); the
     insn issued with cycles left, so no event is due before it.  */
  used = blech_hybrid_before (*cycles, cost);
  if (used)
    {
      ++blech_hybrid_stats[0];
      blech_hybrid_stats[1] += used;
      cycles_inc (cpu, used);
      blech_clock.cycles += used;
      blech_clock.left -= used;
      sim_events_tickn (sd, used);
    }
  blech_cec_state (cpu, before);
  if (write)
    {
      buffer[0] = *value;
      buffer[1] = *value >> 8;
      buffer[2] = *value >> 16;
      buffer[3] = *value >> 24;
      if (sim_core_write_buffer (sd, cpu, write_map, buffer, address, size) != size)
        sim_engine_abort (sd, cpu, PCREG, "QEMU device write at %#x failed", address);
    }
  else
    {
      if (sim_core_read_buffer (sd, cpu, read_map, buffer, address, size) != size)
        sim_engine_abort (sd, cpu, PCREG, "QEMU device read at %#x failed", address);
      *value = buffer[0] | buffer[1] << 8 | (size == 4 ? (bu32) buffer[2] << 16 | (bu32) buffer[3] << 24 : 0);
    }
  blech_cec_state (cpu, after);
  if (after[2] != before[2])
    sim_engine_abort (sd, cpu, PCREG, "QEMU device access at %#x took an interrupt", address);
  next = events->work_pending ? 1 : events->time_from_event + 1;
  budget = next < blech_clock.left ? next : blech_clock.left;
  if (budget > INT32_MAX)
    budget = INT32_MAX;
  blech_hybrid_budget = budget;
  blech_hybrid_next = next;
  *cycles = budget - cost;
  ++blech_hybrid_fast[0];
  return true;
}

/* Rn = CYCLES and Rn = CYCLES2 from QEMU (reg_read): CYCLES as it is at the
   insn, and a read of it loads CYCLES2 from the shadow.  */
uint32_t
blech_hybrid_cycles (int high, int32_t cycles, uint32_t cost)
{
  SIM_CPU *cpu = blech_hybrid_cpu;
  bu64 now;

  ++blech_hybrid_fast[1];
  if (high)
    return CYCLES2REG;
  now = ((bu64) CYCLES2SHDREG << 32 | CYCLESREG)
        + (SYSCFGREG & SYSCFG_CCEN ? blech_hybrid_before (cycles, cost) : 0);
  SET_CYCLES2REG (now >> 32);
  return now;
}

/* CLI and STI from QEMU, see blech_cec_fast in dv-bfin_cec.c.  */
bool
blech_hybrid_cec (int op, uint32_t value, uint32_t *result)
{
  return blech_cec_fast (blech_hybrid_cpu, op, value, result);
}

static void
blech_hybrid_put (SIM_CPU *cpu)
{
  bu32 r[BLECH_SYNC_WORDS];
  int i;

  for (i = 0; i < 16; ++i)
    r[i] = BFIN_CPU_STATE.dpregs[i];
  for (i = 0; i < 4; ++i)
    {
      r[16 + i] = IREG (i);
      r[20 + i] = MREG (i);
      r[24 + i] = BREG (i);
      r[28 + i] = LREG (i);
    }
  for (i = 0; i < 2; ++i)
    {
      r[32 + 2 * i] = AXREG (i) & 0xff;
      r[33 + 2 * i] = AWREG (i);
      r[38 + 3 * i] = LCREG (i);
      r[39 + 3 * i] = LTREG (i);
      r[40 + 3 * i] = LBREG (i);
    }
  r[36] = ASTAT;
  r[37] = RETSREG;
  r[44] = PCREG;
  blech_qemu->set (r);
}

static void
blech_hybrid_take (SIM_CPU *cpu)
{
  bu32 r[BLECH_SYNC_WORDS];
  int i;

  blech_qemu->get (r);
  for (i = 0; i < 16; ++i)
    BFIN_CPU_STATE.dpregs[i] = r[i];
  for (i = 0; i < 4; ++i)
    {
      IREG (i) = r[16 + i];
      MREG (i) = r[20 + i];
      BREG (i) = r[24 + i];
      LREG (i) = r[28 + i];
    }
  for (i = 0; i < 2; ++i)
    {
      /* GNU keeps A.X either as 8 bits or sign-extended; keep its form
         unless the value changed.  */
      if ((AXREG (i) & 0xff) != (r[32 + 2 * i] & 0xff))
        AXREG (i) = r[32 + 2 * i] & 0xff;
      AWREG (i) = r[33 + 2 * i];
      LCREG (i) = r[38 + 3 * i];
      LTREG (i) = r[39 + 3 * i];
      LBREG (i) = r[40 + 3 * i];
    }
  SET_ASTAT (r[36]);
  RETSREG = r[37];
  PCREG = r[44];
}

/* blech_bfin_engine with the instructions run by QEMU between two events.
   A run never crosses an event, so devices, interrupts and time stay with
   the GNU simulator and match its per-cycle loop.  */
static void
blech_hybrid_engine (SIM_DESC sd, SIM_CPU *cpu)
{
  sim_events *events = STATE_EVENTS (sd);

  if (!blech_qemu)
    {
      blech_bfin_engine (sd, cpu);
      return;
    }
  blech_hybrid_report ();
  /* A request ending at a guard stop leaves the flag set; QEMU stops at the
     guard target by itself, so a new request starts in QEMU.  */
  blech_hybrid_gnu_next = false;
  blech_idle_enter (sd);
  while (1)
    {
      if (!blech_clock.left)
        {
          blech_idle_break (BLECH_IDLE_EVENT, PCREG);
          blech_guard.active = 0;
          blech_guard.stopped = 1;
          sim_engine_halt (sd, cpu, cpu, PCREG, sim_stopped, SIM_SIGTRAP);
        }
      if (!blech_clock.remaining && blech_clock.idle)
        {
          int64_t next = events->work_pending ? 1 : events->time_from_event + 1;
          bu32 n = next < blech_clock.left ? next : blech_clock.left;
          blech_idle_break (BLECH_IDLE_EVENT, PCREG);
          blech_clock.cycles += n;
          blech_clock.left -= n;
          if (n == next)
            {
              if (n > 1)
                sim_events_tickn (sd, n - 1);
              if (sim_events_tick (sd))
                sim_events_process (sd);
            }
          else
            sim_events_tickn (sd, n);
          continue;
        }
      if (!blech_clock.remaining)
        {
          if (blech_idle.proving && PCREG == blech_idle.anchor && blech_guard.left != blech_idle.budget
              && blech_idle_end (cpu))
            blech_idle.arrived = blech_idle.proven;
          if (!blech_hybrid_gnu_next && !blech_idle.proving && !blech_idle.arrived && blech_guard.active
              && !(STATE_ENVIRONMENT (sd) == OPERATING_ENVIRONMENT
                   && (SYSCFGREG & SYSCFG_SSSTEP)))
            {
              int64_t next = events->work_pending ? 1 : events->time_from_event + 1;
              int64_t budget = next < blech_clock.left ? next : blech_clock.left;
              struct blech_qemu_run run;
              bu32 used;

              if (budget > INT32_MAX)
                budget = INT32_MAX;
              blech_hybrid_budget = budget;
              blech_hybrid_next = next;
              run.cycles = budget;
              run.insns = blech_guard.left;
              run.stop = blech_guard.target;
              if (run.stop == (bu32) -1 && blech_idle_stops ())
                run.stop = blech_idle.anchor;
              run.last = blech_guard.last;
              run.reason = 0;
              blech_hybrid_put (cpu);
              blech_qemu->run (&run);
              blech_hybrid_take (cpu);
              blech_guard.left = run.insns;
              blech_guard.last = run.last;
              blech_hybrid_gnu_next = run.reason != BLECH_STOP_TIME;
              blech_idle.arrived = run.reason == BLECH_STOP_GUARD && run.stop != blech_guard.target
                                   && PCREG == blech_idle.anchor;
              blech_hybrid_stats[3] += run.reason == BLECH_STOP_GNU;
              /* A device access in the run moved time up to it and set a new budget.  */
              budget = blech_hybrid_budget;
              next = blech_hybrid_next;
              used = run.cycles > 0 ? budget - run.cycles : budget;
              if (used)
                {
                  ++blech_hybrid_stats[0];
                  blech_hybrid_stats[1] += used;
                  cycles_inc (cpu, used);
                  blech_clock.cycles += used;
                  blech_clock.left -= used;
                  blech_clock.remaining = run.cycles < 0 ? -run.cycles : 0;
                  if (used == next)
                    {
                      if (used > 1)
                        sim_events_tickn (sd, used - 1);
                      if (sim_events_tick (sd))
                        sim_events_process (sd);
                    }
                  else
                    sim_events_tickn (sd, used);
                  continue;
                }
            }
          if (blech_idle.arrived)
            {
              int64_t next = events->work_pending ? 1 : events->time_from_event + 1;
              bu32 used = blech_idle_skip (cpu, next < blech_clock.left ? next : blech_clock.left);

              blech_idle.arrived = false;
              if (used)
                {
                  cycles_inc (cpu, used);
                  blech_clock.cycles += used;
                  blech_clock.left -= used;
                  if (used == next)
                    {
                      if (used > 1)
                        sim_events_tickn (sd, used - 1);
                      if (sim_events_tick (sd))
                        sim_events_process (sd);
                    }
                  else
                    sim_events_tickn (sd, used);
                  continue;
                }
            }
          blech_bfin_check (sd, cpu);
          if (blech_idle.proving)
            blech_idle_fetch (cpu);
          step_once (cpu);
          ++blech_hybrid_stats[2];
          blech_clock.remaining = CYCLE_DELAY;
          blech_hybrid_gnu_next = blech_idle.proving;
        }
      if (blech_clock.remaining)
        {
          --blech_clock.remaining;
          cycles_inc (cpu, 1);
        }
      ++blech_clock.cycles;
      --blech_clock.left;
      if (sim_events_tick (sd))
        {
          if (blech_idle.proving)
            {
              /* STI has the CEC look for a waiting interrupt in an event of
                 its own.  An event that leaves the PC and the CEC alone and
                 moves no memory (DMA ends the proof in blech_idle_note)
                 changes nothing the round can see.  */
              bu32 before[7], after[7];

              blech_cec_state (cpu, before);
              before[6] = PCREG;
              sim_events_process (sd);
              blech_cec_state (cpu, after);
              after[6] = PCREG;
              if (memcmp (before, after, sizeof before))
                blech_idle_break (BLECH_IDLE_EVENT, before[6]);
            }
          else
            sim_events_process (sd);
        }
    }
}
