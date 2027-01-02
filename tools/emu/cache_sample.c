/* SPDX-License-Identifier: GPL-2.0-only */
/* The ARM926's caches and branches for devicetime.CacheSample: a Unicorn block hook that runs all the time and a memory
   hook that runs in sampling windows. Both add device ns to `extra`, on top of one cycle an instruction.
   A C block hook costs no measurable run time, a memory hook makes Unicorn about twice as slow (docs/emulator.md). */
#include <stdint.h>

#define SETS 128           /* 16 KiB, 4 ways, 32-byte lines */
#define WAYS 4

struct cache {
    uint32_t tag[SETS][WAYS];     /* line number + 1, 0 = empty */
    uint8_t dirty[SETS][WAYS];
};

struct sample {
    double taken_ns, i_miss_ns, d_fill_ns, d_wb_ns, unc_rd_ns, unc_wr_ns, access_ns, mul_ns;
    double extra;          /* device ns since machine.py last cleared it */
    double g_cost, g_insns;        /* every window's data-side cost and instructions */
    uint64_t base;         /* address of page 0 */
    uint64_t last_end;     /* where the block before ended */
    uint64_t unc_next;     /* the uncached address that continues the last burst */
    uint32_t pages;        /* pages in the tables; index `pages` holds every address outside them */
    uint32_t cap;          /* a page's window instructions are halved, with its cost, when they pass this */
    uint32_t min_insns;    /* a page's own rate counts from this many window instructions, the global one before */
    uint32_t rng;          /* xorshift32 state of the random replacement */
    uint32_t cur;          /* page of the block that runs */
    uint32_t record;       /* the window counts: data-side costs are charged as they happen and kept per page */
    uint32_t block;        /* blocks run, the uncached burst's own block */
    uint32_t unc_block;
    uint32_t *insns;       /* per page, window instructions */
    double *cost;          /* per page, window data-side ns */
    int (*mem_read)(void *, uint64_t, void *, uint64_t);   /* uc_mem_read */
    struct cache ic, dc;
};

static uint32_t page_of(const struct sample *s, uint64_t a)
{
    uint64_t p = (a - s->base) >> 8;
    return a >= s->base && p < s->pages ? (uint32_t)p : s->pages;
}

static uint32_t next_random(struct sample *s)
{
    uint32_t x = s->rng;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    s->rng = x;
    return x;
}

/* Way the line sits in, or -1. On a miss with `fill` the line goes into an empty or a random way; *wb says whether a
   dirty line went out. */
static int look(struct sample *s, struct cache *c, uint32_t line, int fill, int *wb)
{
    uint32_t set = line % SETS, tag = line + 1;
    for (int w = 0; w < WAYS; ++w)
        if (c->tag[set][w] == tag) return w;
    if (!fill) return -1;
    int way = -1;
    for (int w = 0; w < WAYS; ++w)
        if (!c->tag[set][w]) { way = w; break; }
    if (way < 0) way = (int)(next_random(s) % WAYS);
    *wb = c->tag[set][way] && c->dirty[set][way];
    c->tag[set][way] = tag;
    c->dirty[set][way] = 0;
    return -1;
}

static void keep(struct sample *s, double ns)
{
    s->cost[s->cur] += ns;
    s->g_cost += ns;
    s->extra += ns;
}

void blech_cache_block(void *uc, uint64_t address, uint32_t size, void *user)
{
    struct sample *s = user;
    if (address != s->last_end) s->extra += s->taken_ns;
    s->last_end = address + size;
    s->block++;
    uint32_t page = page_of(s, address), n = size / 4;
    s->cur = page;
    int wb = 0;
    for (uint64_t a = address & ~31ull; a < address + size; a += 32)
        if (look(s, &s->ic, (uint32_t)(a >> 5), 1, &wb) < 0) s->extra += s->i_miss_ns;
    if (s->record) {
        s->insns[page] += n;
        s->g_insns += n;
        if (s->insns[page] > s->cap) {
            s->insns[page] >>= 1;
            s->cost[page] *= 0.5;
        }
        uint32_t words[64];
        for (uint32_t done = 0; done < n; done += 64) {
            uint32_t k = n - done < 64 ? n - done : 64;
            if (s->mem_read(uc, address + 4 * done, words, 4 * k)) break;
            for (uint32_t i = 0; i < k; ++i) {
                uint32_t w = words[i];
                if (w >> 28 != 0xF && ((w >> 25) & 7) <= 1 && (w & 0x0F0000F0) == 0x00000090) keep(s, s->mul_ns);
            }
        }
    } else if (s->insns[page] >= s->min_insns) {
        s->extra += n * (s->cost[page] / s->insns[page]);
    } else if (s->g_insns > 0) {
        s->extra += n * (s->g_cost / s->g_insns);
    }
}

void blech_cache_mem(void *uc, int type, uint64_t address, int size, int64_t value, void *user)
{
    struct sample *s = user;
    (void)uc; (void)value;
    int read = type == 16;               /* UC_MEM_READ */
    double ns = 0;
    if (address >= 0xC4000000u && address < 0xC8000000u) {
        /* the words of one ldm or stm come as one burst: only its first access waits for the bus */
        if (address != s->unc_next || s->block != s->unc_block) ns = read ? s->unc_rd_ns : s->unc_wr_ns;
        s->unc_next = address + (uint64_t)size;
        s->unc_block = s->block;
    } else if ((address >= 0xC0000000u && address < 0xC4000000u) || (address >= 0x80000000u && address < 0x80020000u)) {
        uint32_t line = (uint32_t)(address >> 5);
        int wb = 0;
        ns = s->access_ns;
        if (read) {
            if (look(s, &s->dc, line, 1, &wb) < 0) ns += s->d_fill_ns + (wb ? s->d_wb_ns : 0);
        } else {
            int w = look(s, &s->dc, line, 0, &wb);       /* a write miss does not allocate */
            if (w >= 0) s->dc.dirty[line % SETS][w] = 1;
        }
    }
    if (s->record && ns) keep(s, ns);
}
