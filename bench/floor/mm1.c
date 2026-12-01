/* Hand-written M/M/1 (lambda 0.9, mu 1) in C: binary heap of events, xorshift rng, 9 trace
   rows per customer into preallocated columns (t double, kind u8, entity i64).
   The compiled floor for this model. Build: cc -O2 -o mm1 mm1.c -lm */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

typedef struct { double t; int kind; int64_t e; } Ev;
static Ev *heap; static size_t hn;
static void push(Ev v) { size_t i = hn++; heap[i] = v; while (i) { size_t p = (i - 1) / 2; if (heap[p].t <= heap[i].t) break; Ev x = heap[p]; heap[p] = heap[i]; heap[i] = x; i = p; } }
static Ev pop(void) { Ev top = heap[0]; heap[0] = heap[--hn]; size_t i = 0; for (;;) { size_t l = 2 * i + 1, r = l + 1, m = i; if (l < hn && heap[l].t < heap[m].t) m = l; if (r < hn && heap[r].t < heap[m].t) m = r; if (m == i) break; Ev x = heap[m]; heap[m] = heap[i]; heap[i] = x; i = m; } return top; }
static uint64_t s = 88172645463325252ULL;
static double u01(void) { s ^= s << 13; s ^= s >> 7; s ^= s << 17; return (s >> 11) * (1.0 / 9007199254740992.0); }
static double expo(double rate) { return -log(1.0 - u01()) / rate; }

int main(int argc, char **argv) {
    double until = argc > 1 ? atof(argv[1]) : 1e6;
    size_t cap = (size_t)(until * 12) + 64;
    double *ts = malloc(cap * sizeof *ts); uint8_t *kinds = malloc(cap); int64_t *ents = malloc(cap * sizeof *ents);
    int64_t *q = malloc(cap * sizeof *q); size_t qh = 0, qt = 0;
    heap = malloc(1024 * sizeof *heap); hn = 0;
    size_t n = 0; int busy = 0; int64_t nid = 1;
    struct timespec a, b; clock_gettime(CLOCK_MONOTONIC, &a);
    push((Ev){expo(0.9), 0, 0});
    while (hn) {
        Ev v = pop();
        if (v.t > until) break;
        if (v.kind == 0) {
            for (int k = 0; k < 3; k++) { ts[n] = v.t; kinds[n] = k; ents[n++] = v.e; }
            push((Ev){v.t + expo(0.9), 0, nid++});
            q[qt++] = v.e;
        } else {
            for (int k = 5; k < 8; k++) { ts[n] = v.t; kinds[n] = k; ents[n++] = v.e; }
            busy = 0;
        }
        if (!busy && qh < qt) {
            int64_t e2 = q[qh++];
            for (int k = 3; k < 6; k++) { ts[n] = v.t; kinds[n] = k; ents[n++] = e2; }
            push((Ev){v.t + expo(1.0), 1, e2});
            busy = 1;
        }
    }
    clock_gettime(CLOCK_MONOTONIC, &b);
    double wall = (b.tv_sec - a.tv_sec) + (b.tv_nsec - a.tv_nsec) * 1e-9;
    printf("C M/M/1 until %g: %zu rows, %.3f s, %.0f rows/s, %.1f ns/row (checksum %g)\n",
           until, n, wall, n / wall, wall / n * 1e9, ts[n / 2]);
    return 0;
}
