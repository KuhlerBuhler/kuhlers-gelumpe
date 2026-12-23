/* SPDX-License-Identifier: GPL-2.0-only */
/* SH-3 interpreter for the ESX-1 emulator (Hitachi SH7709S, big endian, no FPU, MMU off).

   The core knows the CPU and nothing of the ESX: memory regions it owns are handed in by the
   caller (flash, SDRAM), every other access, on-chip registers included, goes to one callback.
   TRA, EXPEVT and INTEVT (0xFFFFFFD0, D4, D8) live in the core, because exceptions write them.

   Semantics follow Hitachi's SH-3 programming manual. One rule the manual leaves open was taken
   from the firmware: a PC-relative load in a delay slot (MOV.W/MOV.L @(disp,PC), MOVA) counts
   from the address of the slot instruction, as anywhere else (docs/esx-emulator.md).

   Faults (address error, illegal instruction) are taken as the CPU takes them, unless the caller
   asks to stop on them (stop_on): then sh3_run returns with the state of the faulting instruction. */
#include <setjmp.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#if defined(_WIN32)
#define API __declspec(dllexport)
#else
#define API __attribute__((visibility("default")))
#endif
#if defined(_MSC_VER)
#define FORCEINLINE __forceinline
#else
#define FORCEINLINE inline __attribute__((always_inline))
#endif

#define SR_T 0x00000001u
#define SR_S 0x00000002u
#define SR_IMASK 0x000000F0u
#define SR_Q 0x00000100u
#define SR_M 0x00000200u
#define SR_BL 0x10000000u
#define SR_RB 0x20000000u
#define SR_MD 0x40000000u
#define SR_BITS 0x700003F3u

/* Why sh3_run returned. */
enum { STOP_LIMIT = 0, STOP_SLEEP = 1, STOP_EXIT = 2, STOP_FAULT = 3, STOP_HOST = 4, STOP_DOUBLE = 5,
       STOP_HEAD = 6, STOP_LOST = 7 };   /* the core's own (the passes of a loop): sh3_run never returns them */
/* Exceptions that stop the run instead of being taken (stop_on). */
enum { STOP_ON_ADDRESS = 1, STOP_ON_ILLEGAL = 2, STOP_ON_TRAPA = 4 };
/* EXPEVT codes. FETCH is the core's own: an instruction fetch outside the mapped memory. */
enum { EXC_ADDR_READ = 0x0E0, EXC_ADDR_WRITE = 0x100, EXC_TRAPA = 0x160, EXC_ILLEGAL = 0x180,
       EXC_SLOT = 0x1A0, EXC_FETCH = 0x1000 };

enum { REGION_WRITE = 1 };
#define MAX_REGIONS 4
#define MAX_EXITS 64
#define TRACE 256

typedef uint32_t (*mmio_fn)(void *ctx, uint32_t addr, uint32_t value, uint32_t size, uint32_t write);

/* The register file, read and written by the caller as a ctypes structure: keep the layout. */
typedef struct {
    uint32_t r[16];
    uint32_t bank[8];          /* R0-R7 of the bank that is not in use */
    uint32_t sr, gbr, vbr, ssr, spc, mach, macl, pr, pc;
    uint32_t tra, expevt, intevt;
    uint32_t irq_level;        /* priority of the pending interrupt, 0 = none */
    uint32_t irq_intevt;       /* INTEVT code written when it is accepted */
    uint32_t sleeping;
    uint32_t stop;             /* why the last run returned */
    uint32_t stop_on;          /* STOP_ON_* */
    uint32_t fault_code, fault_pc, fault_addr;
    uint32_t trace_pos;
    uint32_t pad;              /* keeps icount at an 8-byte offset on every compiler */
    uint64_t icount;           /* instructions executed, delay slots included */
    uint32_t trace[TRACE];     /* the last PCs */
} sh3_state;

typedef struct {
    uint32_t base, size, flags;
    uint8_t *mem;
} region;

/* ---- the passes of a loop (see "the passes of a loop" below) ---- */
enum { PASSES = 256, PASS_REGS = 22, PASS_MIN = 64, PASS_MAX = 8192, SEEN = 4096, SEEK_WINDOW = 4096, SEEK_WINDOWS = 8,
       RECORD_EVERY = 4,       /* recording costs more than a run, and some passes never come back */
       STRANGERS = 4 };
#define NOWHERE 1u             /* an odd address: no instruction is there */

typedef struct { uint8_t *at; uint32_t n; } span;
typedef struct { span *at; uint8_t *bytes; uint32_t n; } spans;      /* sorted by address, their values span after span */

typedef struct {
    uint32_t before[PASS_REGS], after[PASS_REGS];
    uint32_t count;            /* instructions */
    uint32_t ntail;
    uint32_t failed;           /* the input span that differed last: compared first */
    uint32_t next;             /* the pass that followed last time */
    uint32_t used;
    spans in, out;             /* the bytes read before the pass wrote them, code included; the bytes it wrote */
    uint32_t *tail;            /* its last PCs, as in trace */
    uint64_t id, follows;      /* `rest` holds right after the pass with the id `follows` */
    uint32_t strangers;        /* times it followed another one since */
    spans rest_in, rest_out;   /* what of `in` that pass leaves open, what of `out` it leaves different */
    void *rest;                /* the memory of both */
} pass;

/* One 32-bit word of the host's memory touched by the pass being recorded, a bit per byte. */
typedef struct { uintptr_t word; uint8_t in, out, was[4]; } touched;

typedef struct {
    int off;                   /* sh3_replay */
    int seeking, recording, lost;
    uint32_t head;             /* where a pass begins, NOWHERE without a loop */
    uint32_t top, candidate, window, windows;          /* seeking */
    uint64_t since, seek_at, wait, seen_at;
    uint32_t misses;           /* passes run since the last one replayed */
    uint32_t unknown;          /* passes that no recorded one fitted */
    uint32_t last, clock;
    uint64_t ids;
    pass *all[PASSES];
    uint32_t before[PASS_REGS];
    uint64_t began;
    touched seen[SEEN];
    uint16_t order[SEEN / 2];  /* the used slots of `seen` */
    uint32_t nseen;
    uint64_t replayed;         /* instructions not executed but replayed */
} passes;

typedef struct {
    sh3_state s;
    region reg[MAX_REGIONS];
    int nreg;
    mmio_fn mmio;
    void *ctx;
    uint32_t exits[MAX_EXITS];
    int nexit;
    uint8_t exitmap[8192];     /* bit (pc >> 1) & 0xFFFF: a quick "maybe" before the list */
    jmp_buf fault;
    uint32_t cur;              /* address of the instruction being executed (the slot in a slot) */
    int in_slot;
    int hit[3];                /* the region of the last hit of a fetch, a read and a write (find) */
    uint32_t watch_base, watch_size;   /* the window of physical memory sh3_watch marks */
    uint8_t *watch_exec, *watch_read;  /* one byte per byte of it, set to 1; NULL: not marked */
    passes p;
} sh3;

#define S (&c->s)
#define RN c->s.r[(op >> 8) & 15]
#define RM c->s.r[(op >> 4) & 15]
#define NN ((op >> 8) & 15)
#define MM ((op >> 4) & 15)
#define T (c->s.sr & SR_T)
#define SETT(x) (c->s.sr = (c->s.sr & ~SR_T) | ((x) ? SR_T : 0u))

static void raise_exc(sh3 *c, uint32_t code, uint32_t addr);

/* ---- memory ---------------------------------------------------------------------------- */

enum { FETCH = 0, READ = 1, WRITE = 2 };

/* The bytes of mapped memory at a physical address, or NULL. The region of the last hit of the same kind comes
   first (code, data and stack often sit in different regions); regions do not overlap, so the order finds the same. */
static uint8_t *find(sh3 *c, uint32_t phys, uint32_t n, int kind) {
    region *g = &c->reg[c->hit[kind]];
    uint32_t off = phys - g->base;
    if (!(off < g->size && n <= g->size - off)) {
        int i;
        for (i = 0; i < c->nreg; i++) {
            g = &c->reg[i];
            off = phys - g->base;
            if (off < g->size && n <= g->size - off) break;
        }
        if (i == c->nreg) return NULL;
        c->hit[kind] = i;
    }
    return kind == WRITE && !(g->flags & REGION_WRITE) ? NULL : g->mem + off;
}

/* Sets the bytes of a mask of the watched window (sh3_watch) for n bytes from the physical address phys; bytes
   outside the window are left alone. */
static void mark(sh3 *c, uint8_t *mask, uint32_t phys, uint32_t n) {
    for (uint32_t i = 0; i < n; i++) {
        uint32_t off = phys + i - c->watch_base;
        if (off < c->watch_size) mask[off] = 1;
    }
}

/* The recorded pass reads (`write` 0) or writes n bytes at m. A byte it wrote before is no input any more. */
static void touch(sh3 *c, uint8_t *m, uint32_t n, int write) {
    passes *p = &c->p;
    for (uint32_t i = 0; i < n; i++) {
        uintptr_t at = (uintptr_t)(m + i), word = at & ~(uintptr_t)3;
        uint32_t k = (uint32_t)((word >> 2) * 2654435761u) >> 20 & (SEEN - 1);
        while (p->seen[k].word && p->seen[k].word != word) k = (k + 1) & (SEEN - 1);
        touched *t = &p->seen[k];
        if (!t->word) {
            if (p->nseen == SEEN / 2) { p->lost = 1; return; }
            p->order[p->nseen++] = (uint16_t)k;
            t->word = word;
            t->in = t->out = 0;
        }
        uint8_t bit = (uint8_t)(1u << (at & 3));
        if (write) t->out |= bit;
        else if (!((t->in | t->out) & bit)) { t->in |= bit; t->was[at & 3] = *(m + i); }
    }
}

static void check(sh3 *c, uint32_t a, uint32_t n, int write) {
    if ((a & (n - 1)) || (!(c->s.sr & SR_MD) && (a & 0x80000000u))) raise_exc(c, write ? EXC_ADDR_WRITE : EXC_ADDR_READ, a);
}

/* A data read. `watched` is a constant where it is called: only the watched copy (rd_watched) marks for sh3_watch and
   records a pass. */
static FORCEINLINE uint32_t read_at(sh3 *c, uint32_t a, uint32_t n, int watched) {
    check(c, a, n, 0);
    if (a < 0xE0000000u) {                        /* P0 to P3: the MMU is off, so 29-bit physical */
        uint8_t *m = find(c, a & 0x1FFFFFFFu, n, READ);
        if (watched && m && c->watch_read) mark(c, c->watch_read, a & 0x1FFFFFFFu, n);
        if (watched && m && c->p.recording) touch(c, m, n, 0);
        if (m) return n == 1 ? m[0] : n == 2 ? (uint32_t)(m[0] << 8 | m[1])
                                             : (uint32_t)m[0] << 24 | (uint32_t)m[1] << 16 | (uint32_t)m[2] << 8 | m[3];
    } else if (n == 4 && (a == 0xFFFFFFD0u || a == 0xFFFFFFD4u || a == 0xFFFFFFD8u)) {
        if (watched) c->p.lost = 1;
        return a == 0xFFFFFFD0u ? c->s.tra : a == 0xFFFFFFD4u ? c->s.expevt : c->s.intevt;
    }
    if (watched) c->p.lost = 1;
    return c->mmio ? c->mmio(c->ctx, a, 0, n, 0) : 0;
}

static uint32_t rd(sh3 *c, uint32_t a, uint32_t n) { return read_at(c, a, n, 0); }
static uint32_t rd_watched(sh3 *c, uint32_t a, uint32_t n) { return read_at(c, a, n, 1); }

static FORCEINLINE void write_at(sh3 *c, uint32_t a, uint32_t v, uint32_t n, int watched) {
    check(c, a, n, 1);
    if (a < 0xE0000000u) {
        uint8_t *m = find(c, a & 0x1FFFFFFFu, n, WRITE);
        if (watched && m && c->p.recording) touch(c, m, n, 1);
        if (m) {
            if (n == 1) m[0] = (uint8_t)v;
            else if (n == 2) { m[0] = (uint8_t)(v >> 8); m[1] = (uint8_t)v; }
            else { m[0] = (uint8_t)(v >> 24); m[1] = (uint8_t)(v >> 16); m[2] = (uint8_t)(v >> 8); m[3] = (uint8_t)v; }
            return;
        }
    } else if (n == 4 && (a == 0xFFFFFFD0u || a == 0xFFFFFFD4u || a == 0xFFFFFFD8u)) {
        if (watched) c->p.lost = 1;
        if (a == 0xFFFFFFD0u) c->s.tra = v; else if (a == 0xFFFFFFD4u) c->s.expevt = v; else c->s.intevt = v;
        return;
    }
    if (watched) c->p.lost = 1;
    if (c->mmio) c->mmio(c->ctx, a, v & (n == 4 ? 0xFFFFFFFFu : (1u << 8 * n) - 1), n, 1);
}

static void wr(sh3 *c, uint32_t a, uint32_t v, uint32_t n) { write_at(c, a, v, n, 0); }
static void wr_watched(sh3 *c, uint32_t a, uint32_t v, uint32_t n) { write_at(c, a, v, n, 1); }

/* w is a parameter of the function they are used in (exec, mac_l, mac_w): 1 in the watched copy (sh3_watch) */
#define RB_(a) (w ? rd_watched(c, (a), 1) : rd(c, (a), 1))
#define RW_(a) (w ? rd_watched(c, (a), 2) : rd(c, (a), 2))
#define RL_(a) (w ? rd_watched(c, (a), 4) : rd(c, (a), 4))
#define WB_(a, v) (w ? wr_watched(c, (a), (v), 1) : wr(c, (a), (v), 1))
#define WW_(a, v) (w ? wr_watched(c, (a), (v), 2) : wr(c, (a), (v), 2))
#define WL_(a, v) (w ? wr_watched(c, (a), (v), 4) : wr(c, (a), (v), 4))

static uint32_t fetch(sh3 *c, uint32_t a) {
    uint8_t *m = (a & 1) || a >= 0xE0000000u ? NULL : find(c, a & 0x1FFFFFFFu, 2, FETCH);
    if (!m) {
        c->s.fault_code = EXC_FETCH;
        c->s.fault_pc = a;
        c->s.fault_addr = a;
        c->s.stop = STOP_FAULT;
        longjmp(c->fault, 2);
    }
    return (uint32_t)(m[0] << 8 | m[1]);
}

/* ---- status register, banks, exceptions ------------------------------------------------- */

static int bank_of(uint32_t sr) { return (sr & SR_MD) && (sr & SR_RB); }

static void set_sr(sh3 *c, uint32_t v) {
    v &= SR_BITS;
    if (bank_of(v) != bank_of(c->s.sr)) {
        c->p.lost = 1;
        for (int i = 0; i < 8; i++) { uint32_t t = c->s.r[i]; c->s.r[i] = c->s.bank[i]; c->s.bank[i] = t; }
    }
    c->s.sr = v;
}

/* Exception or interrupt entry: SPC, SSR, privileged mode, bank 1, blocked. IMASK stays. */
static void enter(sh3 *c, uint32_t spc, uint32_t vector) {
    c->s.spc = spc;
    c->s.ssr = c->s.sr;
    set_sr(c, c->s.sr | SR_MD | SR_RB | SR_BL);
    c->s.pc = c->s.vbr + vector;
}

static uint32_t stop_bit(uint32_t code) {
    if (code == EXC_ADDR_READ || code == EXC_ADDR_WRITE) return STOP_ON_ADDRESS;
    if (code == EXC_ILLEGAL || code == EXC_SLOT) return STOP_ON_ILLEGAL;
    return code == EXC_TRAPA ? STOP_ON_TRAPA : 0;
}

/* A fault inside an instruction: unwind to sh3_run, which takes or reports it. */
static void raise_exc(sh3 *c, uint32_t code, uint32_t addr) {
    c->s.fault_code = code;
    c->s.fault_addr = addr;
    /* SPC of a fault in a delay slot is the branch, so the handler can return to it. */
    c->s.fault_pc = c->in_slot ? c->cur - 2 : c->cur;
    longjmp(c->fault, 1);
}

static void illegal(sh3 *c) { raise_exc(c, c->in_slot ? EXC_SLOT : EXC_ILLEGAL, 0); }

static void privileged(sh3 *c) { if (!(c->s.sr & SR_MD)) illegal(c); }

/* ---- instructions ------------------------------------------------------------------------ */

static void step(sh3 *c, uint32_t op);
static void step_watched(sh3 *c, uint32_t op);
static void record_code(sh3 *c, uint32_t pc, uint32_t op);

static int is_branch(uint32_t op) {
    switch (op >> 12) {
    case 0x0: return (op & 0xF0FF) == 0x0003 || (op & 0xF0FF) == 0x0023 || op == 0x000B || op == 0x002B;
    case 0x4: return (op & 0xF0FF) == 0x400B || (op & 0xF0FF) == 0x402B;
    case 0x8: return (op & 0xF900) == 0x8900;      /* bt, bf, bt/s, bf/s */
    case 0xA: case 0xB: return 1;
    case 0xC: return (op & 0xFF00) == 0xC300;      /* trapa */
    default: return 0;
    }
}

/* The delay slot of a branch at `at`, then the jump. The target is taken before the slot runs. `watched` is a constant
   where it is called: only the watched copy (slot_watched) marks for sh3_watch and runs the slot with its handlers. */
static FORCEINLINE void slot_then_jump(sh3 *c, uint32_t at, uint32_t target, int watched) {
    uint32_t slot = fetch(c, at + 2);
    if (watched && c->watch_exec) mark(c, c->watch_exec, (at + 2) & 0x1FFFFFFFu, 2);
    if (watched && c->p.recording) record_code(c, at + 2, slot);
    c->s.trace[c->s.trace_pos++ & (TRACE - 1)] = at + 2;
    c->cur = at + 2;
    c->in_slot = 1;
    if (is_branch(slot)) illegal(c);
    if (watched) step_watched(c, slot); else step(c, slot);
    c->in_slot = 0;
    c->s.icount++;
    c->s.pc = target;
}

static void slot_plain(sh3 *c, uint32_t at, uint32_t target) { slot_then_jump(c, at, target, 0); }
static void slot_watched(sh3 *c, uint32_t at, uint32_t target) { slot_then_jump(c, at, target, 1); }

/* w is a constant in each handler (exec): its copy of the slot */
static FORCEINLINE void delayed(sh3 *c, uint32_t at, uint32_t target, int w) {
    if (w) slot_watched(c, at, target); else slot_plain(c, at, target);
}

static int32_t s8(uint32_t v) { return (int32_t)(int8_t)(v & 0xFF); }
static int32_t s12(uint32_t v) { return (v & 0x800) ? (int32_t)(v & 0xFFF) - 0x1000 : (int32_t)(v & 0xFFF); }
static int32_t s16(uint32_t v) { return (int32_t)(int16_t)(v & 0xFFFF); }

/* One step of the non-restoring division. The manual's four cases (old Q, M) fold into two: subtract when
   old Q equals M, add otherwise; the new Q then follows from the carry or borrow and M alone. */
static void div1(sh3 *c, uint32_t m, uint32_t n) {
    uint32_t *r = c->s.r, old_q = (c->s.sr & SR_Q) != 0, q = r[n] >> 31, mm = (c->s.sr & SR_M) != 0, tmp0, tmp1;
    uint32_t tmp2 = r[m];
    r[n] = (r[n] << 1) | T;
    tmp0 = r[n];
    if (old_q == mm) { r[n] -= tmp2; tmp1 = r[n] > tmp0; }
    else { r[n] += tmp2; tmp1 = r[n] < tmp0; }
    q = mm ? (q ? tmp1 : !tmp1) : (q ? !tmp1 : tmp1);
    c->s.sr = (c->s.sr & ~SR_Q) | (q ? SR_Q : 0);
    SETT(q == mm);
}

static void mac_l(sh3 *c, uint32_t m, uint32_t n, int w) {
    uint32_t *r = c->s.r;
    int32_t tn = (int32_t)RL_(r[n]);
    r[n] += 4;
    int32_t tm = (int32_t)RL_(r[m]);
    r[m] += 4;
    int64_t prod = (int64_t)tn * tm;
    if (c->s.sr & SR_S) {                     /* 48-bit saturation */
        int64_t acc = (int64_t)(((uint64_t)c->s.mach << 32 | c->s.macl) << 16) >> 16;
        acc += prod;
        if (acc > 0x00007FFFFFFFFFFFLL) acc = 0x00007FFFFFFFFFFFLL;
        if (acc < -0x0000800000000000LL) acc = -0x0000800000000000LL;
        c->s.mach = (uint32_t)((uint64_t)acc >> 32);
        c->s.macl = (uint32_t)acc;
    } else {
        uint64_t acc = ((uint64_t)c->s.mach << 32 | c->s.macl) + (uint64_t)prod;
        c->s.mach = (uint32_t)(acc >> 32);
        c->s.macl = (uint32_t)acc;
    }
}

static void mac_w(sh3 *c, uint32_t m, uint32_t n, int w) {
    uint32_t *r = c->s.r;
    int32_t tn = s16(RW_(r[n]));
    r[n] += 2;
    int32_t tm = s16(RW_(r[m]));
    r[m] += 2;
    int32_t prod = tn * tm;
    if (c->s.sr & SR_S) {                     /* 32-bit saturation of MACL, MACH unchanged */
        int64_t acc = (int64_t)(int32_t)c->s.macl + prod;
        if (acc > 0x7FFFFFFFLL) acc = 0x7FFFFFFFLL;
        if (acc < -0x80000000LL) acc = -0x80000000LL;
        c->s.macl = (uint32_t)acc;
    } else {
        uint64_t acc = ((uint64_t)c->s.mach << 32 | c->s.macl) + (uint64_t)(int64_t)prod;
        c->s.mach = (uint32_t)(acc >> 32);
        c->s.macl = (uint32_t)acc;
    }
}

/* One instruction. The decoder's selectors come as parameters: op >> 12, op & 0xF, op & 0xFF and bits 11-8. The
   handlers below pass them as constants, so the compiler folds the nested switches away (step). */
static FORCEINLINE void exec(sh3 *c, uint32_t op, uint32_t hi, uint32_t lo4, uint32_t lo8, uint32_t nn, int w) {
    uint32_t *r = c->s.r, pc = c->cur, n = NN, m = MM, a, v, t;
    switch (hi) {
    case 0x0:
        switch (lo4) {
        case 0x2:
            switch (m) {
            case 0: privileged(c); r[n] = c->s.sr; return;
            case 1: r[n] = c->s.gbr; return;
            case 2: privileged(c); r[n] = c->s.vbr; return;
            case 3: privileged(c); r[n] = c->s.ssr; return;
            case 4: privileged(c); r[n] = c->s.spc; return;
            default:
                if (m & 8) { privileged(c); r[n] = c->s.bank[m & 7]; return; }
                illegal(c); return;
            }
        case 0x3:
            if (m == 0) { t = r[n]; c->s.pr = pc + 4; delayed(c, pc, pc + 4 + t, w); return; }  /* bsrf */
            if (m == 2) { delayed(c, pc, pc + 4 + r[n], w); return; }                           /* braf */
            if (m == 8) return;                                                                 /* pref */
            illegal(c); return;
        case 0x4: WB_(r[n] + r[0], r[m]); return;
        case 0x5: WW_(r[n] + r[0], r[m]); return;
        case 0x6: WL_(r[n] + r[0], r[m]); return;
        case 0x7: c->s.macl = r[n] * r[m]; return;
        case 0x8:
            if (n) break;
            switch (m) {
            case 0: SETT(0); return;
            case 1: SETT(1); return;
            case 2: c->s.mach = c->s.macl = 0; return;
            case 3: privileged(c); return;                 /* ldtlb: the MMU is off */
            case 4: c->s.sr &= ~SR_S; return;
            case 5: c->s.sr |= SR_S; return;
            }
            break;
        case 0x9:
            if (m == 0 && n == 0) return;                  /* nop */
            if (m == 1 && n == 0) { c->s.sr &= ~(SR_M | SR_Q | SR_T); return; }   /* div0u */
            if (m == 2) { r[n] = T; return; }              /* movt */
            break;
        case 0xA:
            if (m == 0) { r[n] = c->s.mach; return; }
            if (m == 1) { r[n] = c->s.macl; return; }
            if (m == 2) { r[n] = c->s.pr; return; }
            break;
        case 0xB:
            if (n) break;
            if (m == 0) { delayed(c, pc, c->s.pr, w); return; }                              /* rts */
            if (m == 1) { privileged(c); c->s.sleeping = 1; c->s.pc = pc + 2; return; }     /* sleep */
            if (m == 2) {                                                                    /* rte */
                privileged(c);
                t = c->s.spc;
                set_sr(c, c->s.ssr);
                delayed(c, pc, t, w);
                return;
            }
            break;
        case 0xC: r[n] = (uint32_t)s8(RB_(r[m] + r[0])); return;
        case 0xD: r[n] = (uint32_t)s16(RW_(r[m] + r[0])); return;
        case 0xE: r[n] = RL_(r[m] + r[0]); return;
        case 0xF: mac_l(c, m, n, w); return;
        }
        illegal(c); return;
    case 0x1: WL_(r[n] + (op & 0xF) * 4, r[m]); return;
    case 0x2:
        switch (lo4) {
        case 0x0: WB_(r[n], r[m]); return;
        case 0x1: WW_(r[n], r[m]); return;
        case 0x2: WL_(r[n], r[m]); return;
        case 0x4: a = r[n] - 1; WB_(a, r[m]); r[n] = a; return;
        case 0x5: a = r[n] - 2; WW_(a, r[m]); r[n] = a; return;
        case 0x6: a = r[n] - 4; WL_(a, r[m]); r[n] = a; return;
        case 0x7: {                                                              /* div0s */
            uint32_t q = r[n] >> 31, mm = r[m] >> 31;
            c->s.sr = (c->s.sr & ~(SR_Q | SR_M)) | (q ? SR_Q : 0) | (mm ? SR_M : 0);
            SETT(q != mm);
            return;
        }
        case 0x8: SETT((r[n] & r[m]) == 0); return;
        case 0x9: r[n] &= r[m]; return;
        case 0xA: r[n] ^= r[m]; return;
        case 0xB: r[n] |= r[m]; return;
        case 0xC: t = r[n] ^ r[m];                                               /* cmp/str */
            SETT(!(t & 0xFF000000u) || !(t & 0x00FF0000u) || !(t & 0x0000FF00u) || !(t & 0x000000FFu)); return;
        case 0xD: r[n] = (r[m] << 16) | (r[n] >> 16); return;                    /* xtrct */
        case 0xE: c->s.macl = (r[n] & 0xFFFF) * (r[m] & 0xFFFF); return;        /* mulu.w */
        case 0xF: c->s.macl = (uint32_t)(s16(r[n]) * s16(r[m])); return;         /* muls.w */
        }
        illegal(c); return;
    case 0x3:
        switch (lo4) {
        case 0x0: SETT(r[n] == r[m]); return;
        case 0x2: SETT(r[n] >= r[m]); return;
        case 0x3: SETT((int32_t)r[n] >= (int32_t)r[m]); return;
        case 0x4: div1(c, m, n); return;
        case 0x5: { uint64_t p = (uint64_t)r[n] * r[m]; c->s.mach = (uint32_t)(p >> 32); c->s.macl = (uint32_t)p; return; }
        case 0x6: SETT(r[n] > r[m]); return;
        case 0x7: SETT((int32_t)r[n] > (int32_t)r[m]); return;
        case 0x8: r[n] -= r[m]; return;
        case 0xA: { uint32_t t1 = r[n] - r[m], t0 = r[n]; r[n] = t1 - T; SETT(t0 < t1 || t1 < r[n]); return; }
        case 0xB: {
            int dest = (int32_t)r[n] < 0, src = ((int32_t)r[m] < 0) + dest;
            r[n] -= r[m];
            int ans = ((int32_t)r[n] < 0) + dest;
            SETT(src == 1 && ans == 1);
            return;
        }
        case 0xC: r[n] += r[m]; return;
        case 0xD: { int64_t p = (int64_t)(int32_t)r[n] * (int32_t)r[m]; c->s.mach = (uint32_t)((uint64_t)p >> 32); c->s.macl = (uint32_t)p; return; }
        case 0xE: { uint32_t t1 = r[n] + r[m], t0 = r[n]; r[n] = t1 + T; SETT(t0 > t1 || t1 > r[n]); return; }
        case 0xF: {
            int dest = (int32_t)r[n] < 0, src = ((int32_t)r[m] < 0) + dest;
            r[n] += r[m];
            int ans = ((int32_t)r[n] < 0) + dest;
            SETT((src == 0 || src == 2) && ans == 1);
            return;
        }
        }
        illegal(c); return;
    case 0x4:
        switch (lo4) {
        case 0xC: t = r[m];                                                      /* shad */
            if ((int32_t)t >= 0) r[n] <<= t & 0x1F;
            else if ((t & 0x1F) == 0) r[n] = (int32_t)r[n] < 0 ? 0xFFFFFFFFu : 0;
            else r[n] = (uint32_t)((int32_t)r[n] >> ((~t & 0x1F) + 1));
            return;
        case 0xD: t = r[m];                                                      /* shld */
            if ((int32_t)t >= 0) r[n] <<= t & 0x1F;
            else if ((t & 0x1F) == 0) r[n] = 0;
            else r[n] >>= (~t & 0x1F) + 1;
            return;
        case 0xF: mac_w(c, m, n, w); return;
        }
        if (lo4 == 0x3 && (m & 8)) { privileged(c); a = r[n] - 4; WL_(a, c->s.bank[m & 7]); r[n] = a; return; }  /* stc.l Rm_BANK,@-Rn */
        if (lo4 == 0x7 && (m & 8)) { privileged(c); v = RL_(r[n]); r[n] += 4; c->s.bank[m & 7] = v; return; }  /* ldc.l @Rm+,Rn_BANK */
        if (lo4 == 0xE && (m & 8)) { privileged(c); c->s.bank[m & 7] = r[n]; return; }                         /* ldc Rm,Rn_BANK */
        switch (lo8) {
        case 0x00: SETT(r[n] >> 31); r[n] <<= 1; return;                         /* shll */
        case 0x01: SETT(r[n] & 1); r[n] >>= 1; return;                           /* shlr */
        case 0x02: a = r[n] - 4; WL_(a, c->s.mach); r[n] = a; return;
        case 0x03: privileged(c); a = r[n] - 4; WL_(a, c->s.sr); r[n] = a; return;
        case 0x04: t = r[n] >> 31; r[n] = (r[n] << 1) | t; SETT(t); return;     /* rotl */
        case 0x05: t = r[n] & 1; r[n] = (r[n] >> 1) | (t << 31); SETT(t); return; /* rotr */
        case 0x06: v = RL_(r[n]); r[n] += 4; c->s.mach = v; return;
        case 0x07: privileged(c); v = RL_(r[n]); r[n] += 4; set_sr(c, v); return;
        case 0x08: r[n] <<= 2; return;
        case 0x09: r[n] >>= 2; return;
        case 0x0A: c->s.mach = r[n]; return;
        case 0x0B: t = r[n]; c->s.pr = pc + 4; delayed(c, pc, t, w); return;    /* jsr */
        case 0x0E: privileged(c); set_sr(c, r[n]); return;
        case 0x10: r[n] -= 1; SETT(r[n] == 0); return;                           /* dt */
        case 0x11: SETT((int32_t)r[n] >= 0); return;                             /* cmp/pz */
        case 0x12: a = r[n] - 4; WL_(a, c->s.macl); r[n] = a; return;
        case 0x13: a = r[n] - 4; WL_(a, c->s.gbr); r[n] = a; return;
        case 0x15: SETT((int32_t)r[n] > 0); return;                              /* cmp/pl */
        case 0x16: v = RL_(r[n]); r[n] += 4; c->s.macl = v; return;
        case 0x17: v = RL_(r[n]); r[n] += 4; c->s.gbr = v; return;
        case 0x18: r[n] <<= 8; return;
        case 0x19: r[n] >>= 8; return;
        case 0x1A: c->s.macl = r[n]; return;
        case 0x1B: v = RB_(r[n]); WB_(r[n], v | 0x80); SETT(v == 0); return;     /* tas.b */
        case 0x1E: c->s.gbr = r[n]; return;
        case 0x20: SETT(r[n] >> 31); r[n] <<= 1; return;                         /* shal */
        case 0x21: SETT(r[n] & 1); r[n] = (uint32_t)((int32_t)r[n] >> 1); return; /* shar */
        case 0x22: a = r[n] - 4; WL_(a, c->s.pr); r[n] = a; return;
        case 0x23: privileged(c); a = r[n] - 4; WL_(a, c->s.vbr); r[n] = a; return;
        case 0x24: t = r[n] >> 31; r[n] = (r[n] << 1) | T; SETT(t); return;     /* rotcl */
        case 0x25: t = r[n] & 1; r[n] = (r[n] >> 1) | (T << 31); SETT(t); return; /* rotcr */
        case 0x26: v = RL_(r[n]); r[n] += 4; c->s.pr = v; return;
        case 0x27: privileged(c); v = RL_(r[n]); r[n] += 4; c->s.vbr = v; return;
        case 0x28: r[n] <<= 16; return;
        case 0x29: r[n] >>= 16; return;
        case 0x2A: c->s.pr = r[n]; return;
        case 0x2B: delayed(c, pc, r[n], w); return;                              /* jmp */
        case 0x2E: privileged(c); c->s.vbr = r[n]; return;
        case 0x33: privileged(c); a = r[n] - 4; WL_(a, c->s.ssr); r[n] = a; return;
        case 0x37: privileged(c); v = RL_(r[n]); r[n] += 4; c->s.ssr = v; return;
        case 0x3E: privileged(c); c->s.ssr = r[n]; return;
        case 0x43: privileged(c); a = r[n] - 4; WL_(a, c->s.spc); r[n] = a; return;
        case 0x47: privileged(c); v = RL_(r[n]); r[n] += 4; c->s.spc = v; return;
        case 0x4E: privileged(c); c->s.spc = r[n]; return;
        }
        illegal(c); return;
    case 0x5: r[n] = RL_(r[m] + (op & 0xF) * 4); return;
    case 0x6:
        switch (lo4) {
        case 0x0: r[n] = (uint32_t)s8(RB_(r[m])); return;
        case 0x1: r[n] = (uint32_t)s16(RW_(r[m])); return;
        case 0x2: r[n] = RL_(r[m]); return;
        case 0x3: r[n] = r[m]; return;
        case 0x4: v = (uint32_t)s8(RB_(r[m])); if (n != m) r[m] += 1; r[n] = v; return;
        case 0x5: v = (uint32_t)s16(RW_(r[m])); if (n != m) r[m] += 2; r[n] = v; return;
        case 0x6: v = RL_(r[m]); if (n != m) r[m] += 4; r[n] = v; return;
        case 0x7: r[n] = ~r[m]; return;
        case 0x8: r[n] = (r[m] & 0xFFFF0000u) | ((r[m] & 0xFF) << 8) | ((r[m] >> 8) & 0xFF); return;
        case 0x9: r[n] = (r[m] >> 16) | (r[m] << 16); return;
        case 0xA: { uint32_t tmp = 0 - r[m]; r[n] = tmp - T; SETT(0 < tmp || tmp < r[n]); return; }   /* negc */
        case 0xB: r[n] = 0 - r[m]; return;
        case 0xC: r[n] = r[m] & 0xFF; return;
        case 0xD: r[n] = r[m] & 0xFFFF; return;
        case 0xE: r[n] = (uint32_t)s8(r[m]); return;
        case 0xF: r[n] = (uint32_t)s16(r[m]); return;
        }
        return;
    case 0x7: r[n] += (uint32_t)s8(op); return;
    case 0x8:
        switch (nn) {
        case 0x0: WB_(r[m] + (op & 0xF), r[0]); return;
        case 0x1: WW_(r[m] + (op & 0xF) * 2, r[0]); return;
        case 0x4: r[0] = (uint32_t)s8(RB_(r[m] + (op & 0xF))); return;
        case 0x5: r[0] = (uint32_t)s16(RW_(r[m] + (op & 0xF) * 2)); return;
        case 0x8: SETT(r[0] == (uint32_t)s8(op)); return;
        case 0x9: if (T) c->s.pc = pc + 4 + 2 * s8(op); return;                         /* bt */
        case 0xB: if (!T) c->s.pc = pc + 4 + 2 * s8(op); return;                        /* bf */
        case 0xD: t = T; delayed(c, pc, t ? pc + 4 + 2 * s8(op) : pc + 4, w); return;  /* bt/s */
        case 0xF: t = T; delayed(c, pc, t ? pc + 4 : pc + 4 + 2 * s8(op), w); return;  /* bf/s */
        }
        illegal(c); return;
    case 0x9: r[n] = (uint32_t)s16(RW_(pc + 4 + (op & 0xFF) * 2)); return;
    case 0xA: delayed(c, pc, pc + 4 + 2 * s12(op), w); return;
    case 0xB: c->s.pr = pc + 4; delayed(c, pc, pc + 4 + 2 * s12(op), w); return;
    case 0xC: {
        uint32_t i = op & 0xFF, g = c->s.gbr;
        switch (nn) {
        case 0x0: WB_(g + i, r[0]); return;
        case 0x1: WW_(g + i * 2, r[0]); return;
        case 0x2: WL_(g + i * 4, r[0]); return;
        case 0x3:                                                                /* trapa */
            if (c->in_slot) illegal(c);
            c->s.fault_code = EXC_TRAPA; c->s.fault_pc = pc; c->s.fault_addr = i;
            longjmp(c->fault, 3);
        case 0x4: r[0] = (uint32_t)s8(RB_(g + i)); return;
        case 0x5: r[0] = (uint32_t)s16(RW_(g + i * 2)); return;
        case 0x6: r[0] = RL_(g + i * 4); return;
        case 0x7: r[0] = ((pc + 4) & ~3u) + i * 4; return;                       /* mova */
        case 0x8: SETT((r[0] & i) == 0); return;
        case 0x9: r[0] &= i; return;
        case 0xA: r[0] ^= i; return;
        case 0xB: r[0] |= i; return;
        case 0xC: v = RB_(g + r[0]); SETT((v & i) == 0); return;
        case 0xD: a = g + r[0]; v = RB_(a); WB_(a, v & i); return;
        case 0xE: a = g + r[0]; v = RB_(a); WB_(a, v ^ i); return;
        case 0xF: a = g + r[0]; v = RB_(a); WB_(a, v | i); return;
        }
        return;
    }
    case 0xD: r[n] = RL_(((pc + 4) & ~3u) + (op & 0xFF) * 4); return;
    case 0xE: r[n] = (uint32_t)s8(op); return;
    default: illegal(c); return;                                                 /* 0xF: FPU, not on the SH7709S */
    }
}

/* ---- the handler table --------------------------------------------------------------------- */

/* One handler per group (op >> 12) and the case its nested switch takes: op & 0xF in groups 0, 2, 3 and 6, op & 0xFF
   in group 4, bits 11-8 in groups 8 and C, the group alone in the others. Each runs exec() with those as constants.
   step() finds the handler of an opcode in a table made once (sh3_new), so an instruction costs one indirect call
   instead of two or three switches; the decoder stays the one above, for the run loop and for delay slots alike.
   There are two sets: h* runs the instructions, hw* also marks for sh3_watch, so a run without the watch tests
   nothing for it (sh3_run). */
typedef void (*handler)(sh3 *c, uint32_t op);
#define HEX16(m, p, w, a) m(p, w, a, 0) m(p, w, a, 1) m(p, w, a, 2) m(p, w, a, 3) m(p, w, a, 4) m(p, w, a, 5) \
                          m(p, w, a, 6) m(p, w, a, 7) m(p, w, a, 8) m(p, w, a, 9) m(p, w, a, A) m(p, w, a, B) \
                          m(p, w, a, C) m(p, w, a, D) m(p, w, a, E) m(p, w, a, F)
#define ROWS16(m, p, w) HEX16(m, p, w, 0) HEX16(m, p, w, 1) HEX16(m, p, w, 2) HEX16(m, p, w, 3) HEX16(m, p, w, 4) \
                        HEX16(m, p, w, 5) HEX16(m, p, w, 6) HEX16(m, p, w, 7) HEX16(m, p, w, 8) HEX16(m, p, w, 9) \
                        HEX16(m, p, w, A) HEX16(m, p, w, B) HEX16(m, p, w, C) HEX16(m, p, w, D) HEX16(m, p, w, E) \
                        HEX16(m, p, w, F)
#define LOW(p, w, g, k) static void p##g##k(sh3 *c, uint32_t op) { exec(c, op, 0x##g, 0x##k, 0, 0, w); }
#define NIB(p, w, g, k) static void p##g##k(sh3 *c, uint32_t op) { exec(c, op, 0x##g, 0, 0, 0x##k, w); }
#define G4(p, w, j, k) static void p##4##j##k(sh3 *c, uint32_t op) { exec(c, op, 0x4, 0x##k, 0x##j##k, 0, w); }
#define ONE(p, w, g) static void p##g(sh3 *c, uint32_t op) { exec(c, op, 0x##g, 0, 0, 0, w); }
#define REF(p, w, g, k) p##g##k,
#define REF4(p, w, j, k) p##4##j##k,
#define HANDLERS(p, w) \
    HEX16(LOW, p, w, 0) ONE(p, w, 1) HEX16(LOW, p, w, 2) HEX16(LOW, p, w, 3) ROWS16(G4, p, w) ONE(p, w, 5) \
    HEX16(LOW, p, w, 6) ONE(p, w, 7) HEX16(NIB, p, w, 8) ONE(p, w, 9) ONE(p, w, A) ONE(p, w, B) HEX16(NIB, p, w, C) \
    ONE(p, w, D) ONE(p, w, E) ONE(p, w, F)
#define TABLE(p) { \
    HEX16(REF, p, 0, 0) p##1, HEX16(REF, p, 0, 2) HEX16(REF, p, 0, 3) ROWS16(REF4, p, 0) p##5, \
    HEX16(REF, p, 0, 6) p##7, HEX16(REF, p, 0, 8) p##9, p##A, p##B, HEX16(REF, p, 0, C) p##D, p##E, p##F }
HANDLERS(h, 0)
HANDLERS(hw, 1)
static const handler handlers[] = TABLE(h);
static const handler watched_handlers[] = TABLE(hw);
static const uint16_t cases[16] = { 16, 1, 16, 16, 256, 1, 16, 1, 16, 1, 1, 1, 16, 1, 1, 1 };   /* handlers per group */
static uint16_t decoded[65536];  /* opcode -> index in handlers; the same for every core, made by the first sh3_new */
static volatile int decoded_ready;

static void decode_all(void) {
    uint16_t first[16], at = 0;
    for (int g = 0; g < 16; g++) { first[g] = at; at = (uint16_t)(at + cases[g]); }
    for (uint32_t op = 0; op < 65536; op++) {
        uint32_t g = op >> 12;
        uint32_t k = cases[g] == 256 ? op & 0xFF : g == 0x8 || g == 0xC ? (op >> 8) & 0xF : cases[g] == 16 ? op & 0xF : 0;
        decoded[op] = (uint16_t)(first[g] + k);
    }
    decoded_ready = 1;
}

static void step(sh3 *c, uint32_t op) { handlers[decoded[op]](c, op); }
static void step_watched(sh3 *c, uint32_t op) { watched_handlers[decoded[op]](c, op); }

/* ---- the run loop ------------------------------------------------------------------------ */

/* STOP_EXIT at an exit address, STOP_HEAD where a pass of the loop begins, else 0. */
static uint32_t is_exit(sh3 *c, uint32_t pc) {
    uint32_t k = (pc >> 1) & 0xFFFF;
    if (!(c->exitmap[k >> 3] & (1u << (k & 7)))) return 0;
    for (int i = 0; i < c->nexit; i++) if (c->exits[i] == pc) return STOP_EXIT;
    return pc == c->p.head ? STOP_HEAD : 0;
}

static void map_exit(sh3 *c, uint32_t pc) {
    uint32_t k = (pc >> 1) & 0xFFFF;
    c->exitmap[k >> 3] |= (uint8_t)(1u << (k & 7));
}

static int irq_ready(sh3 *c) {
    return c->s.irq_level > ((c->s.sr & SR_IMASK) >> 4) && !(c->s.sr & SR_BL);
}

/* ---- the passes of a loop -----------------------------------------------------------------

   A firmware that never sleeps polls its queues in one large loop, thousands of times between two interrupts, and nearly
   every pass does what an earlier one did. A pass that touches only mapped memory and the plain registers is a function
   of what it reads. So the core records it: the registers, every byte it read before writing it (its code included), the
   bytes it wrote and the instructions it took. When the loop's head is reached with the same registers and the same bytes,
   the recorded result is taken over, and nothing the firmware or the host can see differs from running it.

   Not recorded: a pass with a callback, an interrupt, an exception, a change of the register bank, SSR, SPC or a sleep, and
   one that is too long. Not replayed: a pass that would go past the limit, and any while an interrupt is pending. */

static void state_of(sh3 *c, uint32_t *to) {
    sh3_state *s = S;
    memcpy(to, s->r, sizeof s->r);
    to[16] = s->sr; to[17] = s->gbr; to[18] = s->vbr; to[19] = s->mach; to[20] = s->macl; to[21] = s->pr;
}

static void clear_touched(passes *p) {
    for (uint32_t i = 0; i < p->nseen; i++) p->seen[p->order[i]].word = 0;
    p->nseen = 0;
}

static void drop(pass *q) {
    if (q) free(q->rest);
    free(q);
}

/* Drops the loop and its passes; the search for one begins anew. */
static void forget(sh3 *c) {
    passes *p = &c->p;
    for (int i = 0; i < PASSES; i++) { drop(p->all[i]); p->all[i] = NULL; }
    clear_touched(p);
    p->head = NOWHERE;
    p->seeking = p->recording = 0;
    p->misses = p->last = p->clock = 0;
    p->seek_at = c->s.icount;
    memset(c->exitmap, 0, sizeof c->exitmap);
    for (int i = 0; i < c->nexit; i++) map_exit(c, c->exits[i]);
}

/* No loop here: look again later, each time after twice as long, up to 2^26 instructions. */
static void give_up(sh3 *c) {
    passes *p = &c->p;
    forget(c);
    p->wait = p->wait ? p->wait * 2 : 1u << 20;
    if (p->wait > 1u << 26) p->wait = 1u << 26;
    p->seek_at = c->s.icount + p->wait;
}

/* Looks for the head: an address that comes back with the stack at its highest, so in the outermost function that loops.
   1 when it was found. */
static int seek(sh3 *c) {
    passes *p = &c->p;
    sh3_state *s = S;
    if (!p->window || s->r[15] > p->top) {
        p->top = s->r[15];
        p->candidate = s->pc;
        p->since = s->icount;
    } else if (s->pc == p->candidate && s->r[15] == p->top) {
        if (s->icount - p->since >= PASS_MIN) {
            p->seeking = 0;
            p->head = s->pc;
            p->seen_at = s->icount;
            map_exit(c, s->pc);
            return 1;
        }
        p->since = s->icount;
    }
    if (++p->window == SEEK_WINDOW) {
        p->window = 0;
        if (++p->windows == SEEK_WINDOWS) give_up(c);
    }
    return 0;
}

/* An instruction of the recorded pass: its code is an input, and some instructions end the recording. */
static void record_code(sh3 *c, uint32_t pc, uint32_t op) {
    passes *p = &c->p;
    uint32_t g = op & 0xF0FF;
    uint8_t *m = find(c, pc & 0x1FFFFFFFu, 2, FETCH);
    if (m) touch(c, m, 2, 0);
    if (c->s.icount - p->began >= PASS_MAX) p->lost = 1;
    if ((op >> 12) == 0) {                                         /* stc SSR, SPC, Rm_BANK; sleep, rte */
        if ((op & 0xF) == 2 && (op & 0xF0) >= 0x30) p->lost = 1;
        if (op == 0x001B || op == 0x002B) p->lost = 1;
    } else if ((op >> 12) == 4) {                                  /* the same to and from the stack, ldc */
        if (((op & 0xF) == 3 || (op & 0xF) == 7 || (op & 0xF) == 0xE) && (g & 0xF0) >= 0x30) p->lost = 1;
    }
}

static int by_word(const void *a, const void *b) {
    uintptr_t x = ((const touched *)a)->word, y = ((const touched *)b)->word;
    return x < y ? -1 : x > y;
}

typedef struct { spans *to; uint8_t *end; } adder;

/* The next byte of a list of spans, its `total`-th; without memory for them (`at` NULL) it only counts the spans. */
static void add(adder *a, uint8_t *at, uint8_t value, uint32_t total) {
    spans *to = a->to;
    if (!to->n || at != a->end) {
        if (to->at) { to->at[to->n].at = at; to->at[to->n].n = 0; }
        to->n++;
    }
    if (to->at) { to->at[to->n - 1].n++; to->bytes[total] = value; }
    a->end = at + 1;
}

/* The bytes of `list` whose bit is set in `in` or `out`, with their values; returns how many. */
static uint32_t gather(const touched *list, uint32_t n, int out, spans *to) {
    uint32_t total = 0;
    adder a = { to, NULL };
    to->n = 0;
    for (uint32_t i = 0; i < n; i++) {
        uint8_t bits = out ? list[i].out : list[i].in;
        for (uint32_t b = 0; b < 4; b++) {
            if (!(bits >> b & 1)) continue;
            uint8_t *at = (uint8_t *)list[i].word + b;
            add(&a, at, out ? *at : list[i].was[b], total++);
        }
    }
    return total;
}

/* The recording is over: keeps the pass when it came back to the head and nothing spoiled it. */
static void end_pass(sh3 *c) {
    passes *p = &c->p;
    sh3_state *s = S;
    p->recording = 0;
    if (s->stop != STOP_HEAD || p->lost || s->icount == p->began) { clear_touched(p); return; }
    touched *list = (touched *)malloc((p->nseen + 1) * sizeof(touched));
    if (!list) { clear_touched(p); return; }
    uint32_t n = p->nseen, count = (uint32_t)(s->icount - p->began);
    for (uint32_t i = 0; i < n; i++) list[i] = p->seen[p->order[i]];
    clear_touched(p);
    qsort(list, n, sizeof(touched), by_word);
    spans i0 = { NULL, NULL, 0 }, o0 = { NULL, NULL, 0 };
    uint32_t in = gather(list, n, 0, &i0), out = gather(list, n, 1, &o0);
    uint32_t ntail = count < TRACE ? count : TRACE;
    pass *q = (pass *)malloc(sizeof(pass) + (i0.n + o0.n) * sizeof(span) + ntail * sizeof(uint32_t) + in + out);
    if (q) {
        memcpy(q->before, p->before, sizeof q->before);
        state_of(c, q->after);
        q->count = count;
        q->ntail = ntail;
        q->failed = q->next = 0;
        q->used = 1;
        q->id = ++p->ids;
        q->follows = q->strangers = 0;
        q->rest = NULL;
        q->in.at = (span *)(q + 1);
        q->out.at = q->in.at + i0.n;
        q->tail = (uint32_t *)(q->out.at + o0.n);
        q->in.bytes = (uint8_t *)(q->tail + ntail);
        q->out.bytes = q->in.bytes + in;
        gather(list, n, 0, &q->in);
        gather(list, n, 1, &q->out);
        for (uint32_t i = 0; i < ntail; i++) q->tail[i] = s->trace[(s->trace_pos - ntail + i) & (TRACE - 1)];
        while (p->all[p->clock] && p->all[p->clock]->used) {       /* one replayed since the hand passed stays */
            p->all[p->clock]->used = 0;
            p->clock = (p->clock + 1) % PASSES;
        }
        drop(p->all[p->clock]);
        p->all[p->clock] = q;
        if (p->all[p->last]) p->all[p->last]->next = p->clock;
        p->last = p->clock;
        p->clock = (p->clock + 1) % PASSES;
    }
    free(list);
}

static int holds(const spans *list, uint32_t *failed) {
    const uint8_t *bytes = list->bytes;
    for (uint32_t i = 0; i < list->n; i++) {
        if (memcmp(list->at[i].at, bytes, list->at[i].n)) { *failed = i + 1; return 0; }
        bytes += list->at[i].n;
    }
    return 1;
}

static int fits(pass *q, const uint32_t *now) {
    if (memcmp(q->before, now, sizeof q->before)) return 0;
    if (q->failed) {                                               /* 1 + index of the span */
        uint32_t at = q->failed - 1, from = 0;
        for (uint32_t i = 0; i < at; i++) from += q->in.at[i].n;
        if (memcmp(q->in.at[at].at, q->in.bytes + from, q->in.at[at].n)) return 0;
    }
    return holds(&q->in, &q->failed);
}

static void put(const spans *list) {
    const uint8_t *bytes = list->bytes;
    for (uint32_t i = 0; i < list->n; i++) { memcpy(list->at[i].at, bytes, list->at[i].n); bytes += list->at[i].n; }
}

/* A tail that fills the trace is put only when no pass that fills it too follows (next_pass). */
static void put_tail(sh3_state *s, const pass *q) {
    for (uint32_t i = 0; i < q->ntail; i++) s->trace[(s->trace_pos - q->ntail + i) & (TRACE - 1)] = q->tail[i];
}

/* Reads a list of spans at rising addresses. */
typedef struct { const spans *list; uint32_t i, from; } reader;

static const uint8_t *value_at(reader *r, const uint8_t *at) {
    const spans *l = r->list;
    while (r->i < l->n && l->at[r->i].at + l->at[r->i].n <= at) r->from += l->at[r->i++].n;
    return r->i < l->n && l->at[r->i].at <= at ? l->bytes + r->from + (at - l->at[r->i].at) : NULL;
}

/* The bytes of `want` that are not known to hold their value already: right after the pass `a` its outputs and its other
   inputs are known, and before its outputs are written also the inputs of the pass itself (`own`). Returns how many. */
static uint32_t remainder_of(const spans *want, const pass *a, const spans *own, spans *to) {
    static const spans nothing = { NULL, NULL, 0 };
    reader out = { &a->out, 0, 0 }, in = { &a->in, 0, 0 }, self = { own ? own : &nothing, 0, 0 };
    const uint8_t *value = want->bytes;
    uint32_t total = 0;
    adder add_to = { to, NULL };
    to->n = 0;
    for (uint32_t i = 0; i < want->n; i++)
        for (uint32_t k = 0; k < want->at[i].n; k++, value++) {
            uint8_t *at = want->at[i].at + k;
            const uint8_t *known = value_at(&out, at);
            if (!known) known = value_at(&in, at);
            if (!known) known = value_at(&self, at);
            if (!known || *known != *value) add(&add_to, at, *value, total++);
        }
    return total;
}

/* `q` fitted right after `a`: from now on only the remainder is compared and written when it follows `a` again. The
   registers need no comparison, they are a->after both times. */
static void link_after(pass *q, const pass *a) {
    spans i0 = { NULL, NULL, 0 }, o0 = { NULL, NULL, 0 };
    uint32_t in = remainder_of(&q->in, a, NULL, &i0), out = remainder_of(&q->out, a, &q->in, &o0);
    free(q->rest);
    q->follows = q->strangers = 0;
    q->rest = malloc((i0.n + o0.n) * sizeof(span) + in + out + 1);
    if (!q->rest) return;
    q->rest_in.at = (span *)q->rest;
    q->rest_out.at = q->rest_in.at + i0.n;
    q->rest_in.bytes = (uint8_t *)(q->rest_out.at + o0.n);
    q->rest_out.bytes = q->rest_in.bytes + in;
    remainder_of(&q->in, a, NULL, &q->rest_in);
    remainder_of(&q->out, a, &q->in, &q->rest_out);
    q->follows = a->id;
}

/* At the head: replays passes as long as one fits, then has the next one recorded. Elsewhere: starts the search for a
   loop when it is time. */
static void next_pass(sh3 *c, uint64_t limit) {
    passes *p = &c->p;
    sh3_state *s = S;
    if (p->head != NOWHERE && s->icount - p->seen_at > 1u << 22) forget(c);     /* the firmware left the loop */
    if (p->head == NOWHERE) {
        if (!p->seeking && s->icount >= p->seek_at) { p->seeking = 1; p->window = p->windows = 0; }
        return;
    }
    /* a branch at the limit runs its slot too, so icount may be past it */
    if (s->pc != p->head || s->sleeping || s->irq_level || s->icount >= limit) return;
    p->seen_at = s->icount;
    pass *done = NULL;
    for (;;) {
        uint32_t now[PASS_REGS], i, k = p->all[p->last] ? p->all[p->last]->next : 0, differs;
        pass *q = p->all[k];
        int linked = done && q && q->follows == done->id && holds(&q->rest_in, &differs);
        if (!linked) {
            state_of(c, now);
            for (i = 0; i < PASSES; i++, k = (k + 1) % PASSES) if (p->all[k] && fits(p->all[k], now)) break;
            q = i < PASSES ? p->all[k] : NULL;
            if (q && done && (!q->follows || ++q->strangers == STRANGERS)) link_after(q, done);
        }
        if (!q || q->count > limit - s->icount) {
            if (!q) {
                if (++p->misses > 2 * PASSES) { give_up(c); break; }
                if (++p->unknown % RECORD_EVERY) break;
                clear_touched(p);
                p->recording = 1;
                p->lost = 0;
                p->began = s->icount;
                memcpy(p->before, now, sizeof now);
            }
            break;
        }
        put(linked ? &q->rest_out : &q->out);
        memcpy(s->r, q->after, sizeof s->r);
        s->sr = q->after[16]; s->gbr = q->after[17]; s->vbr = q->after[18];
        s->mach = q->after[19]; s->macl = q->after[20]; s->pr = q->after[21];
        s->icount += q->count;
        if (done && done->ntail == TRACE && q->ntail < TRACE) put_tail(s, done);
        s->trace_pos += q->count;
        if (q->ntail < TRACE) put_tail(s, q);
        done = q;
        q->used = 1;
        if (p->all[p->last]) p->all[p->last]->next = k;
        p->last = k;
        if (linked) q->strangers = 0;
        p->misses = 0;
        p->wait = 0;
        p->replayed += q->count;
    }
    if (done && done->ntail == TRACE) put_tail(s, done);
    p->seen_at = s->icount;
}

/* Instructions until the limit or a stop. `w` is a constant at both calls: the copy for sh3_watch marks what runs and
   takes the watched handlers. */
static FORCEINLINE void run(sh3 *c, uint64_t limit, int w) {
    sh3_state *s = S;
    while (s->icount < limit) {
        if (s->irq_level && irq_ready(c)) {
            s->sleeping = 0;
            s->intevt = s->irq_intevt;
            c->p.lost = 1;
            enter(c, s->pc, 0x600);
            if (is_exit(c, s->pc) == STOP_EXIT) { s->stop = STOP_EXIT; return; }
        }
        if (s->sleeping) { s->stop = STOP_SLEEP; return; }
        uint32_t pc = s->pc, op = fetch(c, pc);
        if (w && c->watch_exec) mark(c, c->watch_exec, pc & 0x1FFFFFFFu, 2);
        if (w && c->p.recording) record_code(c, pc, op);
        s->trace[s->trace_pos++ & (TRACE - 1)] = pc;
        c->cur = pc;
        s->pc = pc + 2;
        if (w) step_watched(c, op); else step(c, op);
        s->icount++;
        if (s->stop) return;                                                     /* the host asked, from a callback */
        if ((s->stop = is_exit(c, s->pc)) != 0) return;
        if (w && c->p.recording && c->p.lost) { s->stop = STOP_LOST; return; }
        if (w && c->p.seeking && seek(c)) { s->stop = STOP_HEAD; return; }
    }
}

API uint32_t sh3_run(sh3 *c, uint64_t count) {
    sh3_state *s = S;
    volatile uint64_t limit = s->icount + count;
    s->stop = STOP_LIMIT;
    switch (setjmp(c->fault)) {                    /* the whole controlling expression, as C requires */
    case 0:
        break;
    case 2:                                        /* a fetch outside memory: fetch() set the stop */
        c->in_slot = 0;
        c->p.recording = 0;
        return s->stop;
    default: {
        uint32_t code = s->fault_code;
        c->in_slot = 0;
        c->p.recording = 0;
        if (s->stop_on & stop_bit(code)) { s->pc = s->fault_pc; s->stop = STOP_FAULT; return s->stop; }
        if (s->sr & SR_BL) { s->pc = s->fault_pc; s->stop = STOP_DOUBLE; return s->stop; }   /* the CPU would reset */
        s->icount++;
        if (code == EXC_TRAPA) { s->tra = s->fault_addr << 2; s->expevt = code; enter(c, s->fault_pc + 2, 0x100); }
        else { s->expevt = code; enter(c, s->fault_pc, 0x100); }
        if (is_exit(c, s->pc) == STOP_EXIT) { s->stop = STOP_EXIT; return s->stop; }
        break;
    }
    }
    for (;;) {
        int watching = c->watch_exec || c->watch_read, passing = !watching && !c->p.off;
        if (passing) next_pass(c, limit);
        if (watching || c->p.recording || c->p.seeking) run(c, limit, 1);
        else run(c, limit, 0);
        if (c->p.recording) end_pass(c);
        if (s->stop != STOP_HEAD && s->stop != STOP_LOST) return s->stop;
        s->stop = STOP_LIMIT;
    }
}

/* ---- the interface for the host ---------------------------------------------------------- */

API sh3 *sh3_new(void) {
    if (!decoded_ready) decode_all();
    sh3 *c = (sh3 *)calloc(1, sizeof(sh3));
    if (c) c->p.head = NOWHERE;
    return c;
}

API void sh3_free(sh3 *c) {
    if (c) forget(c);
    free(c);
}

/* Whether the passes of a loop are replayed (on from the start); it changes no result, only how long a run takes. */
API void sh3_replay(sh3 *c, uint32_t on) {
    forget(c);
    c->p.off = !on;
}

/* Instructions so far that were replayed instead of executed; they are part of icount. */
API uint64_t sh3_replayed(sh3 *c) { return c->p.replayed; }

API sh3_state *sh3_regs(sh3 *c) { return &c->s; }

API uint32_t sh3_state_size(void) { return (uint32_t)sizeof(sh3_state); }

/* Power-on reset: PC 0xA0000000, privileged, bank 1, blocked, all interrupts masked. */
API void sh3_reset(sh3 *c) {
    memset(&c->s.r, 0, sizeof c->s.r);
    memset(&c->s.bank, 0, sizeof c->s.bank);
    c->s.sr = SR_MD | SR_RB | SR_BL | SR_IMASK;
    c->s.vbr = 0;
    c->s.pc = 0xA0000000u;
    c->s.expevt = 0;
    c->s.sleeping = 0;
    c->s.irq_level = 0;
}

/* Memory the core reads and writes itself, at a physical (29-bit) address. -1 when every region is taken, -2 for
   one that overlaps a region already mapped (find relies on that). */
API int sh3_map(sh3 *c, uint32_t base, uint32_t size, uint8_t *mem, uint32_t flags) {
    if (c->nreg >= MAX_REGIONS) return -1;
    for (int i = 0; i < c->nreg; i++)
        if ((uint64_t)base < (uint64_t)c->reg[i].base + c->reg[i].size && c->reg[i].base < (uint64_t)base + size) return -2;
    c->reg[c->nreg].base = base;
    c->reg[c->nreg].size = size;
    c->reg[c->nreg].flags = flags;
    c->reg[c->nreg].mem = mem;
    return c->nreg++;
}

API void sh3_set_mmio(sh3 *c, mmio_fn fn, void *ctx) { c->mmio = fn; c->ctx = ctx; }

API int sh3_add_exit(sh3 *c, uint32_t pc) {
    if (c->nexit >= MAX_EXITS) return -1;
    forget(c);                 /* a recorded pass may run through the new exit */
    c->exits[c->nexit++] = pc;
    map_exit(c, pc);
    return 0;
}

API void sh3_clear_exits(sh3 *c) {
    c->nexit = 0;
    forget(c);
}

/* Marks from now on which bytes of the physical window [base, base + size) the CPU runs and reads, one byte per byte
   of it set to 1: in `exec` both bytes of every instruction it fetches, a delay slot's too, in `read` every byte a data
   read of mapped memory takes (a PC-relative literal is one; a fetch and MOVA are not). Accesses through the callback
   are not marked. A mask that is NULL is not kept; both NULL switch the watch off. sh3_run takes the watched copy of
   the handlers only while a mask is set, chosen when it starts: a watch set from a callback marks from the next run. */
API void sh3_watch(sh3 *c, uint32_t base, uint32_t size, uint8_t *exec, uint8_t *read) {
    c->watch_base = base;
    c->watch_size = size;
    c->watch_exec = exec;
    c->watch_read = read;
}

/* Writes SR as LDC does, swapping the banks when the selection changes. */
API void sh3_set_sr(sh3 *c, uint32_t v) { set_sr(c, v); }
