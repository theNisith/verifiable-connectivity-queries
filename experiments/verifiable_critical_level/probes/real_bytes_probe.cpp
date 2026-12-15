// Development probe: exact certificate bytes on real rasters. Not paper evidence.
// Usage: real_bytes_probe grid.bin N queries seed [tile [packed]]
// packed: raw tiles are frame-of-reference bit-packed (min, width, offsets) instead of 16-bit.
// Endpoint-limited pairs (B = an endpoint value) need no ring: the endpoint's raw tile is the barrier.
// grid.bin = N*N int16 (N a power of two, >= 64). Superlevel 4-connectivity; -32768 = never active.
// Schemes (same 8x8-tile Merkle quadtree, same multiproof accounting):
//   A naive : shortest cell path + shortest odd ring, every touched tile sent raw
//   B tile  : byte-weighted search, tiles decided at level B sent as digest (min,max,hash)
//   C block : as B, but decided pyramid nodes above tile level count as one digest
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <queue>
#include <random>
#include <set>
#include <vector>
using namespace std;

int T = 8, RAW = 130;            // tile side; bytes of a raw tile + position
const int DIG = 38;              // (min,max) + 32B hash + position
int N, NT, LV;                   // cells per side, tiles per side, pyramid levels
vector<int16_t> x;
bool packed = false;
vector<int> pk;                  // bytes of each tile when sent as raw data
vector<vector<int16_t>> mn, mx;  // per level, level 0 = tiles
vector<int> order_desc;

struct Dsu {
    vector<int> p;
    Dsu(int n) : p(n, -1) {}
    int f(int a) { while (p[a] >= 0) { if (p[p[a]] >= 0) p[a] = p[p[a]]; a = p[a]; } return a; }
    void u(int a, int b) { a = f(a); b = f(b); if (a == b) return; if (p[a] > p[b]) swap(a, b); p[a] += p[b]; p[b] = a; }
};

int widest(int s, int u) {
    Dsu d(N * N);
    vector<char> on(N * N, 0);
    size_t k = 0;
    while (k < order_desc.size()) {
        int level = x[order_desc[k]];
        while (k < order_desc.size() && x[order_desc[k]] == level) {
            int v = order_desc[k++], r = v / N, c = v % N;
            on[v] = 1;
            if (r && on[v - N]) d.u(v, v - N);
            if (r < N - 1 && on[v + N]) d.u(v, v + N);
            if (c && on[v - 1]) d.u(v, v - 1);
            if (c < N - 1 && on[v + 1]) d.u(v, v + 1);
        }
        if (on[s] && on[u] && d.f(s) == d.f(u)) return level;
    }
    return -32768;
}

// Evidence units for one predicate. unit id = node index; cost = bytes of the node's payload.
struct Units { vector<int> id; vector<int> cost; vector<int> level, ti, tj; vector<char> raw; };
Units units(int B, bool low, int scheme) {  // low: ring (all <= B); else corridor (all >= B)
    Units U;
    U.id.assign(N * N, -1);
    vector<vector<int>> node(LV);
    for (int l = 0; l < LV; l++) node[l].assign((NT >> l) * (NT >> l), -1);
    for (int l = LV - 1; l >= 0; l--) {
        int w = NT >> l;
        for (int i = 0; i < w; i++)
            for (int j = 0; j < w; j++) {
                if (l < LV - 1 && node[l + 1][(i / 2) * (w / 2) + j / 2] >= 0) { node[l][i * w + j] = node[l + 1][(i / 2) * (w / 2) + j / 2]; continue; }
                bool decided = low ? mx[l][i * w + j] <= B : mn[l][i * w + j] >= B;
                bool use = l == 0 || (scheme == 2 && decided);
                if (!use) continue;
                node[l][i * w + j] = (int)U.cost.size();
                int full = l == 0 ? pk[i * w + j] : DIG;
                bool dig = l > 0 || (scheme > 0 && decided && DIG <= full);
                U.cost.push_back(dig ? DIG : full); U.raw.push_back(!dig);
                U.level.push_back(l); U.ti.push_back(i); U.tj.push_back(j);
            }
    }
    for (int r = 0; r < N; r++)
        for (int c = 0; c < N; c++) U.id[r * N + c] = node[0][(r / T) * NT + c / T];
    return U;
}

// Corridor: cheapest path through active cells (cost = units entered; plain BFS for scheme A).
vector<int> corridor(const Units& U, int B, int s, int u, int scheme) {
    vector<long long> dist(N * N, 1LL << 60);
    vector<int> par(N * N, -1);
    priority_queue<pair<long long, int>, vector<pair<long long, int>>, greater<pair<long long, int>>> q;
    dist[s] = scheme ? U.cost[U.id[s]] : 0;
    q.push({dist[s], s});
    while (!q.empty()) {
        auto [d, v] = q.top(); q.pop();
        if (d != dist[v]) continue;
        if (v == u) break;
        int r = v / N, c = v % N;
        int nb[4] = {r ? v - N : -1, r < N - 1 ? v + N : -1, c ? v - 1 : -1, c < N - 1 ? v + 1 : -1};
        for (int w : nb) {
            if (w < 0 || x[w] < B) continue;
            long long step = scheme == 0 ? 1 : (U.id[w] != U.id[v] ? 1000LL * U.cost[U.id[w]] : 1);
            if (d + step < dist[w]) { dist[w] = d + step; par[w] = v; q.push({d + step, w}); }
        }
    }
    set<int> out;
    for (int v = u; v >= 0; v = par[v]) out.insert(U.id[v]);
    return vector<int>(out.begin(), out.end());
}

// Ring: cheapest closed 8-walk of low cells (x <= B) with odd crossing parity w.r.t. an L walk s->u.
// A grid-boundary "exterior" node closes open barriers. Heuristic: sources capped at MAXSRC.
vector<int> ring(const Units& U, int B, int s, int u, int scheme) {
    const int MAXSRC = 48;
    int sr = s / N, sc = s % N, ur = u / N, uc = u % N;
    double hy = sr + 0.5131, vx = uc + 0.5173;
    double hx0 = min(sc + 0.5173, vx), hx1 = max(sc + 0.5173, vx), vy0 = min(hy, ur + 0.5131), vy1 = max(hy, ur + 0.5131);
    auto cross = [&](double y0, double x0, double y1, double x1) {
        int n = 0;
        if ((y0 - hy) * (y1 - hy) < 0) { double xx = x0 + (hy - y0) * (x1 - x0) / (y1 - y0); if (xx > hx0 && xx < hx1) n++; }
        if ((x0 - vx) * (x1 - vx) < 0) { double yy = y0 + (vx - x0) * (y1 - y0) / (x1 - x0); if (yy > vy0 && yy < vy1) n++; }
        return n & 1;
    };
    auto extpar = [&](int v) {  // parity from cell centre straight out to its nearest-side boundary
        int r = v / N, c = v % N;
        double cy = r + .5, cx = c + .5;
        if (r == 0) return cross(cy, cx, 0, cx);
        if (r == N - 1) return cross(cy, cx, N, cx);
        if (c == 0) return cross(cy, cx, cy, 0);
        return cross(cy, cx, cy, N);
    };
    int E = N * N;
    vector<int> border;
    for (int v = 0; v < N * N; v++) { int r = v / N, c = v % N; if (x[v] <= B && (r == 0 || c == 0 || r == N - 1 || c == N - 1)) border.push_back(v); }
    auto neighbours = [&](int v, auto&& fn) {
        if (v == E) { for (int w : border) fn(w, extpar(w)); return; }
        int r = v / N, c = v % N;
        for (int dr = -1; dr <= 1; dr++)
            for (int dc = -1; dc <= 1; dc++) {
                if (!dr && !dc) continue;
                int rr = r + dr, cc = c + dc;
                if (rr < 0 || cc < 0 || rr >= N || cc >= N || x[rr * N + cc] > B) continue;
                fn(rr * N + cc, cross(r + .5, c + .5, rr + .5, cc + .5));
            }
        if (r == 0 || c == 0 || r == N - 1 || c == N - 1) fn(E, extpar(v));
    };
    vector<int> src;
    auto consider = [&](int r, int c) {
        if (r < 0 || c < 0 || r >= N || c >= N || x[r * N + c] > B) return;
        bool odd = false;
        neighbours(r * N + c, [&](int, int p) { if (p) odd = true; });
        if (odd) src.push_back(r * N + c);
    };
    for (int c = min(sc, uc); c <= max(sc, uc); c++) consider((int)hy, c);
    for (int r = min(sr, ur); r <= max(sr, ur); r++) consider(r, (int)vx);
    size_t stride = src.size() / MAXSRC + 1;
    long long best = 1LL << 60;
    vector<int> bestCells;
    int M = N * N + 1;
    vector<long long> dist(2 * M, 1LL << 60);
    vector<int> par(2 * M, -1), touched;
    for (size_t k = 0; k < src.size(); k += stride) {
        int s0 = src[k];
        priority_queue<pair<long long, int>, vector<pair<long long, int>>, greater<pair<long long, int>>> q;
        for (int v : touched) { dist[v] = 1LL << 60; par[v] = -1; }
        touched.clear();
        dist[s0] = 0; touched.push_back(s0); q.push({0, s0});
        while (!q.empty()) {
            auto [d, state] = q.top(); q.pop();
            if (d != dist[state]) continue;
            if (d >= best) break;
            if (state == s0 + M) {
                best = d; bestCells.clear();
                for (int v = state; v >= 0; v = par[v]) if (v % M != E) bestCells.push_back(v % M);
                break;
            }
            int v = state % M, side = state / M;
            neighbours(v, [&](int w, int p) {
                long long step = scheme == 0 ? 1 : ((w != E && (v == E || U.id[w] != U.id[v])) ? 1000LL * U.cost[U.id[w]] : 1);
                int ns = w + (side ^ p) * M;
                if (d + step < dist[ns]) { if (dist[ns] == (1LL << 60)) touched.push_back(ns); dist[ns] = d + step; par[ns] = state; q.push({d + step, ns}); }
            });
        }
    }
    set<int> out;
    for (int v : bestCells) out.insert(U.id[v]);
    return vector<int>(out.begin(), out.end());
}

// Client check using only revealed evidence: s reaches u through revealed cells >= B,
// and s cannot reach u when every revealed cell <= B is removed (i.e. at level B+1).
bool verify(const Units& Uc, const vector<int>& cu, const Units& Ur, const vector<int>& ru, int endpoint, int B, int s, int u) {
    set<int> c(cu.begin(), cu.end()), r(ru.begin(), ru.end());
    auto flood = [&](auto&& open) {
        vector<char> seen(N * N, 0);
        vector<int> st{s}; seen[s] = 1;
        if (!open(s)) return false;
        while (!st.empty()) {
            int v = st.back(); st.pop_back();
            if (v == u) return true;
            int y = v / N, z = v % N;
            int nb[4] = {y ? v - N : -1, y < N - 1 ? v + N : -1, z ? v - 1 : -1, z < N - 1 ? v + 1 : -1};
            for (int w : nb) if (w >= 0 && !seen[w] && open(w)) { seen[w] = 1; st.push_back(w); }
        }
        return false;
    };
    bool joined = flood([&](int v) { return x[v] >= B && c.count(Uc.id[v]); });
    if (endpoint >= 0) return joined && x[endpoint] == B;
    bool leak = flood([&](int v) { return !(x[v] <= B && r.count(Ur.id[v])); });
    return joined && !leak;
}

// Merkle multiproof bytes for a set of revealed (level, i, j) nodes with payload costs.
struct Node { int l, i, j, cost, raw; };
long long proof_bytes(vector<Node> ev) {
    set<pair<int, int>> shown, anc;
    auto key = [&](int l, int i, int j) { return make_pair(l, i * NT + j); };
    stable_sort(ev.begin(), ev.end(), [](const Node& a, const Node& b) { return a.raw > b.raw; });  // raw beats digest
    long long payload = 0;
    vector<Node> kept;
    for (auto& n : ev) if (shown.insert(key(n.l, n.i, n.j)).second) kept.push_back(n);
    for (auto& n : kept) {
        bool covered = false;  // a digest under an already revealed coarser digest adds nothing
        for (int l = n.l + 1, i = n.i / 2, j = n.j / 2; l < LV; l++, i /= 2, j /= 2) if (shown.count(key(l, i, j))) covered = true;
        if (covered && !n.raw) continue;
        payload += n.cost;
        for (int l = n.l + 1, i = n.i / 2, j = n.j / 2; l < LV; l++, i /= 2, j /= 2) anc.insert(key(l, i, j));
    }
    long long extra = 0;
    for (auto& a : anc) {
        int l = a.first, i = a.second / NT, j = a.second % NT;
        extra += 4;
        for (int di = 0; di < 2; di++)
            for (int dj = 0; dj < 2; dj++) {
                auto k = key(l - 1, 2 * i + di, 2 * j + dj);
                if (!shown.count(k) && !anc.count(k)) extra += 32;
            }
    }
    return payload + extra + 32;  // + signed root reference
}

int main(int argc, char** argv) {
    if (argc < 5 || argc > 7) { fprintf(stderr, "usage: grid.bin N queries seed [tile]\n"); return 2; }
    if (argc >= 6) { T = atoi(argv[5]); RAW = 2 * T * T + 2; }
    packed = argc == 7;
    N = atoi(argv[2]); int Q = atoi(argv[3]); unsigned seed = atoi(argv[4]);
    NT = N / T; LV = 1; while ((NT >> (LV - 1)) > 1) LV++;
    x.resize((size_t)N * N);
    FILE* f = fopen(argv[1], "rb");
    if (!f || fread(x.data(), 2, x.size(), f) != x.size()) { fprintf(stderr, "read failed\n"); return 1; }
    fclose(f);
    mn.resize(LV); mx.resize(LV);
    mn[0].assign(NT * NT, 32767); mx[0].assign(NT * NT, -32768);
    for (int r = 0; r < N; r++)
        for (int c = 0; c < N; c++) { int t = (r / T) * NT + c / T; mn[0][t] = min(mn[0][t], x[r * N + c]); mx[0][t] = max(mx[0][t], x[r * N + c]); }
    pk.assign(NT * NT, RAW);
    if (packed)
        for (int t = 0; t < NT * NT; t++) {
            int bits = 0;
            while ((1 << bits) <= mx[0][t] - mn[0][t]) bits++;
            pk[t] = 2 + 3 + (T * T * bits + 7) / 8;
        }
    for (int l = 1; l < LV; l++) {
        int w = NT >> l;
        mn[l].assign(w * w, 32767); mx[l].assign(w * w, -32768);
        for (int i = 0; i < 2 * w; i++)
            for (int j = 0; j < 2 * w; j++) { int p = (i / 2) * w + j / 2, c = i * 2 * w + j; mn[l][p] = min(mn[l][p], mn[l - 1][c]); mx[l][p] = max(mx[l][p], mx[l - 1][c]); }
    }
    order_desc.resize(N * N);
    for (int v = 0; v < N * N; v++) order_desc[v] = v;
    stable_sort(order_desc.begin(), order_desc.end(), [](int a, int b) { return x[a] > x[b]; });

    mt19937 rng(seed);
    auto cell = [&]() { int v; do { int r = N / 16 + rng() % (N - N / 8), c = N / 16 + rng() % (N - N / 8); v = r * N + c; } while (x[v] == -32768); return v; };
    int done = 0, doneLim = 0, blocked = 0, tries = 0, sampled = 0;
    printf("q,B,A,B_tile,C_block,corrB,corrC,ringB,ringC,rawB,rawC,limited\n");
    while ((done < Q || doneLim < Q) && tries++ < Q * 200) {
        int s = cell(), u = cell();
        if (abs(s / N - u / N) + abs(s % N - u % N) < N / 3) continue;
        int B = widest(s, u);
        if (B == -32768) continue;
        bool limited = B == min(x[s], x[u]);
        sampled++; blocked += limited;
        if (limited ? doneLim >= Q : done >= Q) continue;
        long long bytes[3], corr[3], rng_[3]; int raw[3];
        for (int scheme = 0; scheme < 3; scheme++) {
            Units Uc = units(B, false, scheme);
            auto cu = corridor(Uc, B, s, u, scheme);
            Units Ur; vector<int> ru; int end = -1;
            vector<Node> b;
            if (limited) {
                int e = end = x[s] <= x[u] ? s : u;
                b.push_back({0, (e / N) / T, (e % N) / T, pk[((e / N) / T) * NT + (e % N) / T], 1});
            } else {
                Ur = units(B, true, scheme);
                ru = ring(Ur, B, s, u, scheme);
                for (int k : ru) b.push_back({Ur.level[k], Ur.ti[k], Ur.tj[k], Ur.cost[k], Ur.raw[k]});
            }
            if ((limited || !ru.empty()) && !verify(Uc, cu, Ur, ru, end, B, s, u)) { fprintf(stderr, "VERIFY FAILED scheme %d\n", scheme); return 1; }
            vector<Node> a, all;
            for (int k : cu) a.push_back({Uc.level[k], Uc.ti[k], Uc.tj[k], Uc.cost[k], Uc.raw[k]});
            all = a; all.insert(all.end(), b.begin(), b.end());
            bytes[scheme] = b.empty() ? -1 : proof_bytes(all);
            corr[scheme] = proof_bytes(a); rng_[scheme] = proof_bytes(b);
            raw[scheme] = 0; for (auto& n : all) raw[scheme] += n.raw;
        }
        printf("%d,%d,%lld,%lld,%lld,%lld,%lld,%lld,%lld,%d,%d,%d\n", done + doneLim, B, bytes[0], bytes[1], bytes[2], corr[1], corr[2], rng_[1], rng_[2], raw[1], raw[2], (int)limited);
        fflush(stdout);
        if (limited) doneLim++; else done++;
    }
    fprintf(stderr, "ring=%d limited=%d limited_share=%.2f\n", done, doneLim, sampled ? (double)blocked / sampled : 0.0);
}
