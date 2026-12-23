/* SPDX-License-Identifier: GPL-2.0-or-later */
/* The inner loop of machine.Machine in C: slices, interrupt lines, timers, and the registers the firmware uses most
   (interrupt controller, timers, GPIO, the DSP host port). The same arithmetic as the Python code, step by step and in
   doubles like Python floats, so both give the same device time and the same machine state; test_arm_core.py holds that.
   Everything else (UART, SPI, card, USB, the watchdog, the modelled routines) stays in Python and is called from here
   (native_core.py). Without this library machine.py runs its own loop. */
#include <math.h>
#include <stdint.h>

#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API
#endif

enum { AINTC = 0xFFFEE000u, GPIO = 0x01E26000u, WD_TIMER = 0x01C21000u, WDTCR = 0x01C21028u,
       DSP_DATA = 0x60000000u, DSP_CTRL = 0x60000002u, DSP_SYNC = 0x2C, GNLR_NONE = 0x100, NONE_PENDING = 0x80000000u };
enum { P_TIMER = 0, P_AINTC = 4, P_GPIO = 6, PAGES = 7, WORDS = 1024, TIMERS = 4, RECENT = 3000, NS_PAGES = 4096 };
enum { DONE = 0, LOOK = 1, WATCHDOG = 2, UC_ERROR = 3, ABORT = 4 };

struct timer {
    double hz, period, last;             /* period of its interrupt in ns, last: the edge count last seen */
    uint32_t event, known, runs, seen;   /* known: period and runs were worked out from the registers as they are */
    uint32_t cfg_known[2], mode[2], prd[2];
};

struct ns_page { uint32_t page, have; double ns; };

struct core {
    double time_ns, deadline, ns_per_insn, wd_expire;
    double uart_next, usb_wake;          /* device time of the next UART byte and USB event, inf for none */
    double mmc_irq_ns, mmc_cell;
    double flat_ns, poll_ns, cycle_ns;   /* NS_PER_INSN, POLL_NS, devicetime.CYCLE_NS */
    double cache_every, cache_length, cache_warm;
    double until, start;                 /* the end of the run and the start of the running slice */
    uint64_t insns, idle_waits, ran, budget;
    void *uc;
    uint8_t *ram;                        /* 0xC0000000, 128 MiB */
    int (*emu_start)(void *, uint64_t, uint64_t, uint64_t, uint64_t);
    int (*emu_stop)(void *);
    int (*reg_read)(void *, int, void *);
    int (*reg_write)(void *, int, const void *);
    int (*mem_read)(void *, uint64_t, void *, uint64_t);
    uint32_t (*slow_read)(uint32_t a, uint32_t size);
    void (*slow_write)(uint32_t a, uint32_t value, uint32_t size);
    double (*register_ns)(uint32_t a, uint32_t write);
    void (*uart_lines)(void);
    void (*usb_lines)(void);
    void (*mmc_raised)(void);
    int (*service)(void);                /* at an exit address: 1 when the slice is over */
    double (*rate)(uint32_t cpsr);
    void (*cache_begin)(void);
    void (*refresh)(void);
    void (*cache_block)(void *, uint64_t, uint32_t, void *);     /* cache_sample.c's block hook, called from ours */
    void *cache_user;
    double *cache_extra, *cache_g_insns; /* its struct, NULL without it */
    uint32_t *cache_record;
    int32_t r_pc, r_cpsr, r_spsr, r_lr;
    uint32_t blocks;                     /* slices end between two blocks of code (blech_core_block), not at a count */
    uint32_t in_handler, settled, lined; /* the running slice: in a handler; its time is charged; the lines were looked at */
    uint32_t entries[4];
    uint32_t slice, isr_step;
    uint32_t raw[4], enabled[4], uart_level[4];
    uint32_t card_locked;                /* the card's lock switch, GPIO 4.0 */
    uint32_t cmr[256];
    uint32_t nest_level, handshake, mmc_event;
    uint32_t pace, poll_stop, tx_idle, halt, abort, foreign, usb_on, mmc_pending, cache_open;
    uint32_t py_mmio;                    /* a method of the register model was replaced: Python answers every access */
    uint32_t dsp_ctl[7], dsp_ctl_n, dsp_xfer[3], dsp_xfer_on, dsp_lo, dsp_hi;
    uint32_t gpio[8], in_mask[8], in_level[8], light_pins, flash_pin, hold_pin;
    int32_t light;                       /* the backlight pins as the model last heard of them, -1: not known */
    uint32_t recent_at, recent_n, recent[RECENT];
    struct timer timer[TIMERS];
    struct ns_page ns[2][NS_PAGES];
    uint32_t regs[PAGES][WORDS];
};

API uint32_t blech_core_size(void) { return (uint32_t)sizeof(struct core); }

/* Python's float // float */
static double floordiv(double v, double w)
{
    double mod = fmod(v, w), div = (v - mod) / w;
    if (mod != 0.0 && (w < 0) != (mod < 0)) div -= 1.0;
    if (div == 0.0) return 0.0;
    double fl = floor(div);
    return div - fl > 0.5 ? fl + 1.0 : fl;
}

static uint32_t reg(struct core *c, int id)
{
    uint32_t v = 0;
    c->reg_read(c->uc, id, &v);
    return v;
}

static int page_of(uint32_t a)
{
    switch (a >> 12) {
    case 0x01C20: return 0;
    case 0x01C21: return 1;
    case 0x01F0C: return 2;
    case 0x01F0D: return 3;
    case 0xFFFEE: return P_AINTC;
    case 0xFFFEF: return P_AINTC + 1;
    case 0x01E26: return P_GPIO;
    }
    return -1;
}

static void note(struct core *c, uint32_t a)
{
    c->recent[c->recent_at] = a;
    c->recent_at = (c->recent_at + 1) % RECENT;
    if (c->recent_n < RECENT) c->recent_n++;
}

static double register_ns(struct core *c, uint32_t a, uint32_t write)
{
    uint32_t page = a >> 12;
    struct ns_page *p = &c->ns[write][page % NS_PAGES];
    if (!p->have || p->page != page) {
        p->ns = c->register_ns(a, write);
        p->page = page;
        p->have = 1;
    }
    return p->ns;
}

/* ---- interrupts ---- */
API uint32_t blech_core_highest(const struct core *c, uint32_t fiq)
{
    uint32_t best = NONE_PENDING, best_cmr = 0;
    for (uint32_t w = 0; w < 4; ++w)
        for (uint32_t live = c->raw[w] & c->enabled[w]; live; live &= live - 1) {
            uint32_t i = w * 32 + (uint32_t)__builtin_ctz(live), cmr = c->cmr[i];
            if ((cmr < 2) != (fiq != 0) || (!fiq && cmr >= c->nest_level)) continue;
            if (best == NONE_PENDING || cmr < best_cmr) best = i, best_cmr = cmr;
        }
    return best;
}

static void bits(uint32_t *target, uint32_t word, uint32_t v, int add)
{
    /* word_off * 8 + i of machine._bits: the offset counts bytes, so it is the word's first line */
    for (uint32_t i = 0; i < 32; ++i)
        if (v >> i & 1) {
            uint32_t n = word * 8 + i;
            if (n >= 128) continue;
            if (add) target[n >> 5] |= 1u << (n & 31);
            else target[n >> 5] &= ~(1u << (n & 31));
        }
}

static void aintc_write(struct core *c, uint32_t off, uint32_t v)
{
    uint32_t w = (v & 0x7F) >> 5, bit = 1u << (v & 31);
    if (off == 0x20) c->raw[w] |= bit;
    else if (off == 0x24) c->raw[w] &= ~bit;
    else if (off == 0x28) c->enabled[w] |= bit;
    else if (off == 0x2C) c->enabled[w] &= ~bit;
    else if (off == 0x1C) c->nest_level = v & 0x1FF;
    else if (off >= 0x200 && off < 0x210) bits(c->raw, off - 0x200, v, 1);
    else if (off >= 0x280 && off < 0x290) bits(c->raw, off - 0x280, v, 0);
    else if (off >= 0x300 && off < 0x310) bits(c->enabled, off - 0x300, v, 1);
    else if (off >= 0x380 && off < 0x390) bits(c->enabled, off - 0x380, v, 0);
    else if (off >= 0x400 && off < 0x500)
        for (uint32_t i = 0; i < 4; ++i) c->cmr[off - 0x400 + i] = v >> (8 * i) & 0xFF;
}

/* ---- timers ---- */
static uint32_t treg(const struct core *c, int t, uint32_t off) { return c->regs[P_TIMER + t][off / 4]; }

API void blech_core_timers_changed(struct core *c)
{
    for (int t = 0; t < TIMERS; ++t) c->timer[t].known = c->timer[t].cfg_known[0] = c->timer[t].cfg_known[1] = 0;
}

static struct timer *timer_period(struct core *c, int t)
{
    struct timer *m = &c->timer[t];
    if (!m->known) {
        m->runs = (treg(c, t, 0x44) & 1) && (treg(c, t, 0x20) >> 6 & 3) == 2;
        m->period = ((double)treg(c, t, 0x18) + 1.0) / m->hz * 1e9;
        m->known = 1;
    }
    return m;
}

/* 1 with *v set, 0 when the half does not count (then the watchdog may) */
static int timer_count(struct core *c, int t, uint32_t upper, uint32_t *v)
{
    struct timer *m = &c->timer[t];
    if (!m->cfg_known[upper]) {
        uint32_t tgcr = treg(c, t, 0x24), tcr = treg(c, t, 0x20), prd = treg(c, t, upper ? 0x1C : 0x18);
        m->mode[upper] = (tgcr >> 2 & 3) == 2 || !(tgcr >> upper & 1) ? 0 : tcr >> (upper ? 22 : 6) & 3;
        m->prd[upper] = prd ? prd : 0xFFFFFFFFu;
        m->cfg_known[upper] = 1;
    }
    if (!m->mode[upper]) return 0;
    uint64_t ticks = (uint64_t)(c->time_ns * m->hz / 1e9), prd = m->prd[upper];
    *v = (uint32_t)(m->mode[upper] == 2 ? ticks % (prd + 1) : ticks < prd ? ticks : prd);
    return 1;
}

/* ---- register access ---- */
API uint64_t blech_core_read(void *uc, uint64_t off, unsigned size, void *user)
{
    struct core *c = ((void **)user)[0];
    uint32_t a = (uint32_t)((uintptr_t)((void **)user)[1] + off), v;
    note(c, a);
    int p = page_of(a);
    uint32_t r = a & 0xFFF;
    if (p >= 0 && p < TIMERS && (r == 0x10 || r == 0x14)) {      /* firmware delay loops */
        c->time_ns += c->pace ? register_ns(c, a, 0) : c->poll_ns;
        if (c->time_ns >= c->deadline) {
            c->poll_stop = 1;
            c->emu_stop(uc);
        }
        if (timer_count(c, p, r == 0x14, &v)) return v;
        return a >> 12 == WD_TIMER >> 12 ? c->slow_read(a, 0) : 0;      /* size 0: only the count */
    }
    if (c->pace) c->time_ns += register_ns(c, a, 0);
    if (c->py_mmio) return c->slow_read(a, size);
    if (a == DSP_CTRL) return 0x85;
    if (a == DSP_DATA) {
        if (!c->dsp_xfer_on || !c->dsp_xfer[2]) return 0;
        uint32_t at = c->dsp_xfer[1];
        if (at >= c->dsp_lo && at <= c->dsp_hi) return c->slow_read(a, size);
        c->dsp_xfer[1] += 2;
        c->dsp_xfer[2]--;
        return 0;
    }
    if (p < 0 || r & 3 || a == WDTCR) return c->slow_read(a, size);
    if (p == P_AINTC) {
        if (r == 0x900 || r == 0x904) return blech_core_highest(c, r == 0x900);
        if (r == 0x1C) return c->nest_level;
    } else if (p == P_GPIO && r >= 0x10 && r < 0x100) {
        uint32_t pair = (r - 0x10) / 0x28, reg_off = (r - 0x10) % 0x28, w = c->gpio[pair];
        if (reg_off == 0x04) return w;
        if (reg_off == 0x10) {
            w = (w & ~c->in_mask[pair]) | c->in_level[pair];
            if (pair == 2) w = (w & ~1u) | c->card_locked;
            if (pair == 3) {
                c->handshake ^= 2;
                w = (w & ~2u) | c->handshake;
            }
            return w;
        }
    }
    return c->regs[p][r / 4];
}

API void blech_core_write(void *uc, uint64_t off, unsigned size, uint64_t value, void *user)
{
    struct core *c = ((void **)user)[0];
    uint32_t a = (uint32_t)((uintptr_t)((void **)user)[1] + off), v = (uint32_t)value;
    (void)uc;
    note(c, a);
    if (c->pace) c->time_ns += register_ns(c, a, 1);
    if (c->py_mmio) { c->slow_write(a, v, size); return; }
    if (a == DSP_DATA) {
        if (c->dsp_xfer_on && c->dsp_xfer[2]) {
            c->dsp_xfer[1] += 2;
            c->dsp_xfer[2]--;
        }
        return;
    }
    if (a == DSP_CTRL) {
        if (!c->dsp_ctl_n && (v & 0xFFFF) == DSP_SYNC) return;
        c->dsp_ctl[c->dsp_ctl_n++] = v & 0xFFFF;
        if (c->dsp_ctl_n == 7) {
            c->dsp_xfer[0] = c->dsp_ctl[0];
            c->dsp_xfer[1] = c->dsp_ctl[2] << 16 | c->dsp_ctl[1];
            c->dsp_xfer[2] = c->dsp_ctl[3];
            c->dsp_xfer_on = 1;
            c->dsp_ctl_n = 0;
        }
        return;
    }
    int p = page_of(a);
    uint32_t r = a & 0xFFF;
    if (p < 0 || r & 3 || a == WDTCR) { c->slow_write(a, v, size); return; }
    if (p == P_GPIO && r >= 0x10 && r < 0x100) {
        uint32_t pair = (r - 0x10) / 0x28, reg_off = (r - 0x10) % 0x28, old = c->gpio[pair], w = old;
        int moves = reg_off == 0x04 || reg_off == 0x08 || reg_off == 0x0C;
        if (reg_off == 0x04) w = v;
        else if (reg_off == 0x08) w |= v;
        else if (reg_off == 0x0C) w &= ~v;
        /* the light, the flash's chip select and the power hold have a model behind the pin */
        if ((pair == 3 && moves && ((old ^ w) | v) & c->light_pins && c->light != (int32_t)(w & c->light_pins))
            || (pair == 1 && (old ^ w) & c->flash_pin) || (pair == 3 && old & c->hold_pin && !(w & c->hold_pin))) {
            c->slow_write(a, v, size);
            return;
        }
        c->gpio[pair] = w;
    } else if (p == P_AINTC || p == P_AINTC + 1)
        aintc_write(c, a - AINTC, v);
    c->regs[p][r / 4] = v;
    if (p < TIMERS) blech_core_timers_changed(c);
}

/* ---- the loop ---- */
API double blech_core_next_event(struct core *c)
{
    double at = c->wd_expire;
    for (int t = 0; t < TIMERS; ++t) {
        struct timer *m = timer_period(c, t);
        if (!m->runs) continue;
        double edge = (floordiv(c->time_ns, m->period) + 1.0) * m->period;
        if (edge < at) at = edge;
    }
    if (c->uart_next < at) at = c->uart_next;
    if (c->mmc_pending) {
        double cell = (floordiv(c->time_ns, c->mmc_irq_ns) + 1.0) * c->mmc_irq_ns;
        if (cell < at) at = cell;
    }
    if (c->usb_on && c->usb_wake < at) at = c->usb_wake;
    return at;
}

API uint32_t blech_core_slice_length(struct core *c, uint32_t in_isr)
{
    c->deadline = blech_core_next_event(c);
    double left = c->deadline - c->time_ns;
    int masked = 0;
    if (reg(c, c->r_cpsr) & 0x80)
        for (int w = 0; w < 4; ++w) masked |= (c->raw[w] & c->enabled[w]) != 0;
    double most = in_isr || c->nest_level < GNLR_NONE || masked ? c->isr_step : c->slice;
    double fits = left < INFINITY ? ceil(left / c->ns_per_insn) : c->slice;
    if (fits < most) most = fits;
    return most < 1.0 ? 1 : (uint32_t)most;
}

static int waiting(struct core *c, uint32_t pc)
{
    uint32_t w = 0;
    if (c->tx_idle) return 1;
    if (pc < 4 || reg(c, c->r_cpsr) & 0x20) return 0;
    uint32_t at = pc - 4;
    if (at >= 0xC0000000u && at < 0xC8000000u && !(at & 3)) w = *(uint32_t *)(c->ram + (at - 0xC0000000u));
    else if (c->mem_read(c->uc, at, &w, 4)) return 0;
    return (w & 0xFFFF0FFFu) == 0xEE070F90u;             /* mcr p15, 0, Rd, c7, c0, 4 */
}

static int at_entry(const struct core *c, uint32_t pc)
{
    return pc == c->entries[0] || pc == c->entries[1] || pc == c->entries[2] || pc == c->entries[3];
}

API void blech_core_lines(struct core *c)
{
    if (c->time_ns >= c->uart_next) c->uart_lines();
    for (int w = 0; w < 4; ++w) c->raw[w] |= c->uart_level[w];
    for (int t = 0; t < TIMERS; ++t) {
        struct timer *m = timer_period(c, t);
        if (!m->runs) continue;
        double n = floordiv(c->time_ns, m->period);
        if (m->seen && n != m->last) c->raw[m->event >> 5] |= 1u << (m->event & 31);
        m->last = n;
        m->seen = 1;
    }
    double cell = floordiv(c->time_ns, c->mmc_irq_ns);
    if (cell != c->mmc_cell) {
        c->mmc_cell = cell;
        if (c->mmc_pending) {
            c->raw[c->mmc_event >> 5] |= 1u << (c->mmc_event & 31);
            c->mmc_raised();
        }
    }
    if (c->usb_on) c->usb_lines();
}

API uint32_t blech_core_irq_line(const struct core *c)
{
    return c->regs[P_AINTC][0x10 / 4] & 1 && c->regs[P_AINTC + 1][0x500 / 4] & 2
        && !(blech_core_highest(c, 0) & NONE_PENDING);
}

API void blech_core_irq(struct core *c)
{
    uint32_t cpsr = reg(c, c->r_cpsr);
    if (cpsr & 0x80 || !blech_core_irq_line(c)) return;
    uint32_t back = reg(c, c->r_pc) + 4, mode = (cpsr & ~0x3Fu) | 0x92, vector = 0x18;
    c->reg_write(c->uc, c->r_cpsr, &mode);
    c->reg_write(c->uc, c->r_spsr, &cpsr);
    c->reg_write(c->uc, c->r_lr, &back);
    c->reg_write(c->uc, c->r_pc, &vector);
}

/* The cache sampler at the start of a slice (devicetime.CacheSample.begin). 0 when its window opens or closes: that adds or
   removes a hook, which Python does and which cannot be done while code runs. */
static int cache_ready(struct core *c)
{
    if (!c->cache_extra) return 1;
    double phase = c->cache_every ? fmod(c->time_ns, c->cache_every) : 0.0;
    int open = phase < c->cache_length || !c->cache_every;
    if (open != (int)c->cache_open) return 0;
    *c->cache_record = open && (phase >= c->cache_warm || !c->cache_every || !*c->cache_g_insns);
    *c->cache_extra = 0.0;
    return 1;
}

/* What the slice's instructions cost, unless a wait or a poll loop ended it. */
static void charge(struct core *c, uint32_t count, int sample)
{
    if (c->cache_extra) {
        double charged = count * c->cycle_ns + *c->cache_extra;
        c->time_ns += rint(charged);
        if (sample) c->ns_per_insn = charged / count;
    } else
        c->time_ns += rint(count * c->ns_per_insn);
}

static uint32_t counted(const struct core *c)
{
    return (uint32_t)(c->blocks && c->ran > c->budget ? c->ran : c->budget);
}

/* Between two slices without leaving the running code, what blech_core_run does there: 1 when the next slice has begun, 0
   when the run has to stop for it (an interrupt is taken, the rate is sampled, the run or a 100 ms cell ends). */
static int carry_on(struct core *c)
{
    if (c->foreign || c->poll_stop || c->tx_idle || c->abort || (!c->cache_extra && !c->in_handler)) return 0;
    uint32_t count = counted(c);
    charge(c, count, 1);
    c->insns += count;
    c->settled = 1;
    if (c->halt || c->time_ns >= c->until || c->time_ns >= c->wd_expire
        || floordiv(c->time_ns, 1e8) != floordiv(c->start, 1e8)) return 0;
    blech_core_lines(c);
    c->lined = 1;
    uint32_t cpsr = reg(c, c->r_cpsr);
    if (c->abort || c->halt || (!(cpsr & 0x80) && blech_core_irq_line(c)) || !cache_ready(c)) return 0;
    int in_isr = (cpsr & 0x1F) == 0x12;
    c->in_handler = in_isr || c->nest_level < GNLR_NONE;
    c->budget = blech_core_slice_length(c, (uint32_t)in_isr);
    c->start = c->time_ns;
    c->ran = c->settled = c->lined = 0;
    return 1;
}

/* A block hook, called before the block runs; a stop here comes in front of it. Unicorn's own count is a hook on every
   instruction and costs more than the instructions themselves. */
API void blech_core_block(void *uc, uint64_t address, uint32_t size, void *user)
{
    struct core *c = user;
    if (c->ran >= c->budget && !carry_on(c)) {
        c->emu_stop(uc);
        return;
    }
    c->ran += size / 4;
    if (c->cache_block) c->cache_block(uc, address, size, c->cache_user);
}

/* One slice (Machine.run_slice): 0, or the error of uc_emu_start; `abort` is set when a Python callback raised. With `blocks`
   it may be the last of several that blech_core_block carried on. */
API int blech_core_slice(struct core *c, double limit)
{
    uint32_t cpsr = reg(c, c->r_cpsr);
    int in_isr = (cpsr & 0x1F) == 0x12, ran = 0;
    c->in_handler = in_isr || c->nest_level < GNLR_NONE;
    c->budget = blech_core_slice_length(c, (uint32_t)in_isr);
    c->start = c->time_ns;
    c->until = limit;
    c->poll_stop = c->tx_idle = c->settled = c->lined = 0;
    c->ran = 0;
    if (!cache_ready(c)) c->cache_begin();
    if (c->abort) return 0;
    int over = at_entry(c, reg(c, c->r_pc)) && c->service();
    if (c->abort) return 0;
    if (!over) {
        int error = c->emu_start(c->uc, reg(c, c->r_pc) | (cpsr & 0x20 ? 1 : 0), 0, 0, c->blocks ? 0 : c->budget);
        if (c->foreign) c->refresh();                     /* a Python hook may have changed anything */
        if (c->abort || error) return error;
        ran = 1;
    }
    if (c->settled) return 0;
    uint32_t count = counted(c), pc = reg(c, c->r_pc);
    c->insns += count;
    int wait = waiting(c, pc);
    if (wait && !c->tx_idle) c->idle_waits++;
    if (wait && blech_core_highest(c, 0) & NONE_PENDING) {
        double now = c->time_ns + (c->cache_extra ? rint(*c->cache_extra) : 0.0), next = blech_core_next_event(c);
        if (limit < next) next = limit;
        c->time_ns = next > now ? next : now;
    } else if (c->poll_stop)
        c->time_ns += c->cache_extra ? rint(*c->cache_extra) : 0.0;
    else
        charge(c, count, ran && !wait);
    if (!c->cache_extra && ran && !c->in_handler && !wait && !c->poll_stop && !at_entry(c, pc)) {
        cpsr = reg(c, c->r_cpsr);
        c->ns_per_insn = !c->pace || cpsr & 0x20 ? c->flat_ns : c->rate(cpsr);
    }
    return 0;
}

/* Machine.run_until's loop up to `until` ns. LOOK: a 100 ms cell of device time went by. `error` takes Unicorn's. */
API int blech_core_run(struct core *c, double until, int *error)
{
    while (c->time_ns < until && !c->halt) {
        *error = blech_core_slice(c, until);
        if (c->abort) return ABORT;
        if (*error) return UC_ERROR;
        if (c->time_ns >= c->wd_expire) return WATCHDOG;
        if (!c->lined) blech_core_lines(c);
        if (c->abort) return ABORT;
        blech_core_irq(c);
        if (floordiv(c->time_ns, 1e8) != floordiv(c->start, 1e8)) return LOOK;
    }
    return DONE;
}
