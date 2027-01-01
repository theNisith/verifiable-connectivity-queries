// Native prover and verifier for resolution-independent critical-level certificates.
//
// Data model
//   One to four int16 layers (VOID = -32768) on one grid are padded with VOID to an n x n square, n = 2^L. A query
//   names a field f: integer weights over the layers, an offset, and an optional mask layer (struct Field). A cell is
//   active at threshold t iff f is defined there and f >= t. Connectivity is 4-neighbour.
//   The critical level B of a query (s, u) is the largest t at which s and u are connected.
//
// Authenticated min/max Merkle quadtree (leaves = k x k buckets, k = 2^b)
//   leaf     D = SHA256(0x10 || raw bucket, int16 LE, layer by layer, row-major)
//   internal D = SHA256(0x11 || h(c00) || h(c01) || h(c10) || h(c11))
//   node     h = SHA256(tag || level u8 || m u8 || i u32 || j u32 || (min i16, max i16) per layer || D), tag 0 leaf / 1 internal
//   The client trusts a manifest (rows, cols, L, b, number of layers m, root hash).
//
// Certificate for (s, u) with answer B
//   corridor: quadtree blocks with lower bound of f >= B, consecutive blocks share an edge, s in first, u in last
//             -> s and u are connected at every t <= B.
//   witness at B+1: either one block with upper bound of f <= B containing s or u (endpoint case), or a closed walk
//             of blocks with upper bound <= B (8-adjacent, may pass through the exterior of the grid) whose
//             polyline crosses the reference walk Gamma(s -> u) an odd number of times
//             -> s and u are disconnected at every t > B.
//   Blocks are maximal quadtree nodes satisfying the predicate, capped at level `cap`:
//   cap = 0 gives cell certificates, cap = b gives tile certificates, cap = L gives block certificates.
//
// Usage
//   vcl_native bench <rows> <cols> <b> <cap|tile|block|cell> <field> <pairs.txt> <layer.i16>...
//       builds the tree, then for each line "sr sc ur uc" proves, serialises, verifies and prints
//       one JSON line. Also prints a JSON header with build statistics.
//   vcl_native prove <rows> <cols> <b> <cap> <field> <sr> <sc> <ur> <uc> <manifest.out> <cert.out> <layer.i16>...
//   vcl_native verify <manifest> <cert> <field> <sr> <sc> <ur> <uc>      prints "ACCEPT B" or "REJECT reason"
#include <algorithm>
#include <chrono>
#include <cinttypes>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <map>
#include <set>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

#include "sha256.h"

namespace vcl {

constexpr int16_t VOID = -32768;
constexpr int64_t S = 20000;               // geometry scale per cell (exact integer arithmetic)
constexpr int64_t D1 = 262, D2 = 346;      // perturbation of the reference walk (0.0131, 0.0173 cells)
constexpr uint64_t EXT = ~0ULL;            // exterior node of the ring graph

struct Fail : std::runtime_error {
  using std::runtime_error::runtime_error;
};

// ---------------------------------------------------------------- keys and geometry
inline uint64_t key(int l, uint64_t i, uint64_t j) { return (uint64_t(l) << 58) | (i << 29) | j; }
inline int klev(uint64_t k) { return int(k >> 58); }
inline uint64_t ki(uint64_t k) { return (k >> 29) & ((1ULL << 29) - 1); }
inline uint64_t kj(uint64_t k) { return k & ((1ULL << 29) - 1); }

struct Rect {  // closed square in scaled coordinates
  int64_t r0, r1, c0, c1;
};
inline Rect rect_of(uint64_t k) {
  int64_t s = int64_t(1) << klev(k);
  int64_t i = int64_t(ki(k)), j = int64_t(kj(k));
  return {i * s * S, (i + 1) * s * S, j * s * S, (j + 1) * s * S};
}
struct Pt {
  int64_t y, x;
};
inline Pt centre(const Rect& a) { return {(a.r0 + a.r1) / 2, (a.c0 + a.c1) / 2}; }

// Intersection of two closed squares: returns false if empty. `seg` true if it has positive length.
inline bool contact(const Rect& a, const Rect& b, Pt& p, bool& seg) {
  int64_t r0 = std::max(a.r0, b.r0), r1 = std::min(a.r1, b.r1);
  int64_t c0 = std::max(a.c0, b.c0), c1 = std::min(a.c1, b.c1);
  if (r0 > r1 || c0 > c1) return false;
  p = {(r0 + r1) / 2, (c0 + c1) / 2};
  seg = (r1 > r0) || (c1 > c0);
  return true;
}
// Point where the segment from a block's centre leaves the grid (first touched side: top, bottom, left, right).
inline bool boundary_point(const Rect& a, int64_t N, Pt& p) {
  Pt c = centre(a);
  if (a.r0 == 0) { p = {0, c.x}; return true; }
  if (a.r1 == N) { p = {N, c.x}; return true; }
  if (a.c0 == 0) { p = {c.y, 0}; return true; }
  if (a.c1 == N) { p = {c.y, N}; return true; }
  return false;
}

struct Gamma {  // reference walk: (sy, sx) -> (sy, ux) -> (uy, ux), perturbed off the lattice
  int64_t hy, hx0, hx1, vx, vy0, vy1;
  Gamma(int sr, int sc, int ur, int uc) {
    hy = sr * S + S / 2 + D1;
    hx0 = sc * S + S / 2 + D2;
    hx1 = uc * S + S / 2 + D2;
    vx = hx1;
    vy0 = hy;
    vy1 = ur * S + S / 2 + D1;
  }
};
// Exact geometry needs |coordinate| <= 2^16 cells * S; products then fit in 64 bits (< 5.2e18), so int64 is
// enough when the compiler lacks a 128-bit integer (MSVC). The loader rejects larger grids.
#if defined(__SIZEOF_INT128__) && !defined(VCL_NO_INT128)
using wide = __int128;
#else
using wide = int64_t;
#endif
// sign of num/den - h for den != 0, exact
inline int cmp_frac(wide num, wide den, wide h) {
  // compare num/den with h
  wide lhs = num - h * den;
  if (den < 0) lhs = -lhs;
  return (lhs > 0) - (lhs < 0);
}
// Crossings of segment PQ with Gamma: 0/1/2, or -1 if degenerate (passes through a vertex of Gamma).
inline int crossings(Pt P, Pt Q, const Gamma& g) {
  int cnt = 0;
  // horizontal piece y = hy, x in [min(hx0,hx1), max]
  {
    wide a = P.y - g.hy, b = Q.y - g.hy;
    if ((a < 0 && b > 0) || (a > 0 && b < 0)) {
      // x* = P.x + (hy - P.y) * (Q.x - P.x) / (Q.y - P.y)
      wide den = Q.y - P.y;
      wide num = wide(P.x) * den + wide(g.hy - P.y) * (Q.x - P.x);
      int64_t lo = std::min(g.hx0, g.hx1), hi = std::max(g.hx0, g.hx1);
      int c1 = cmp_frac(num, den, lo), c2 = cmp_frac(num, den, hi);
      if (c1 == 0 || c2 == 0) return -1;
      if (c1 > 0 && c2 < 0) ++cnt;
    }
  }
  {
    wide a = P.x - g.vx, b = Q.x - g.vx;
    if ((a < 0 && b > 0) || (a > 0 && b < 0)) {
      wide den = Q.x - P.x;
      wide num = wide(P.y) * den + wide(g.vx - P.x) * (Q.y - P.y);
      int64_t lo = std::min(g.vy0, g.vy1), hi = std::max(g.vy0, g.vy1);
      int c1 = cmp_frac(num, den, lo), c2 = cmp_frac(num, den, hi);
      if (c1 == 0 || c2 == 0) return -1;
      if (c1 > 0 && c2 < 0) ++cnt;
    }
  }
  return cnt;
}
// Parity contributed by the ring step a -> b (EXT allowed on one side). -1 = degenerate or not touching.
inline int step_parity(uint64_t a, uint64_t b, const Gamma& g, int64_t N) {
  if (a == EXT && b == EXT) return -1;
  if (a == EXT || b == EXT) {
    uint64_t k = a == EXT ? b : a;
    Rect r = rect_of(k);
    Pt p;
    if (!boundary_point(r, N, p)) return -1;
    int c = crossings(centre(r), p, g);
    return c < 0 ? -1 : (c & 1);
  }
  Rect ra = rect_of(a), rb = rect_of(b);
  Pt p;
  bool seg;
  if (!contact(ra, rb, p, seg)) return -1;
  int c1 = crossings(centre(ra), p, g), c2 = crossings(p, centre(rb), g);
  if (c1 < 0 || c2 < 0) return -1;
  return (c1 + c2) & 1;
}

// ---------------------------------------------------------------- layers and query-time fields
constexpr int MAXL = 4;               // layers per tree
constexpr int32_t NEG = INT32_MIN;    // "inactive at every threshold"

struct Stats {  // per-layer (min, max) of a block; VOID counts as the smallest value
  int16_t mn[MAXL], mx[MAXL];
};

// f = sum_k w[k] * layer_k + c, defined where every used layer is valid and the mask (if any) is positive.
struct Field {
  int m = 1;
  int32_t w[MAXL] = {1, 0, 0, 0};
  int32_t c = 0;
  int mask = -1;
  bool used(int k) const { return w[k] != 0 || k == mask; }
  // lower bound of f over the block's cells, NEG if some cell may be inactive at every threshold
  int32_t lo(const Stats& s) const {
    int64_t v = c;
    for (int k = 0; k < m; ++k) {
      if (!used(k)) continue;
      if (s.mn[k] == VOID) return NEG;
      if (k == mask) { if (s.mn[k] <= 0) return NEG; continue; }
      v += int64_t(w[k]) * (w[k] > 0 ? s.mn[k] : s.mx[k]);
    }
    return int32_t(v);  // parse_field guarantees NEG < v <= INT32_MAX
  }
  // upper bound of f over the block's active cells, NEG if no cell can ever be active
  int32_t hi(const Stats& s) const {
    int64_t v = c;
    for (int k = 0; k < m; ++k) {
      if (!used(k)) continue;
      if (s.mx[k] == VOID) return NEG;
      if (k == mask) { if (s.mx[k] <= 0) return NEG; continue; }
      v += int64_t(w[k]) * (w[k] > 0 ? s.mx[k] : s.mn[k]);  // mn may be VOID: still an upper bound
    }
    return int32_t(v);  // parse_field guarantees NEG < v <= INT32_MAX
  }
};

// ---------------------------------------------------------------- hashing
inline void put_u32(Sha256& h, uint32_t v) {
  uint8_t b[4] = {uint8_t(v), uint8_t(v >> 8), uint8_t(v >> 16), uint8_t(v >> 24)};
  h.update(b, 4);
}
inline void put_i16(Sha256& h, int16_t v) {
  uint8_t b[2] = {uint8_t(uint16_t(v)), uint8_t(uint16_t(v) >> 8)};
  h.update(b, 2);
}
inline Hash node_hash(int tag, int l, uint32_t i, uint32_t j, const Stats& st, int m, const Hash& D) {
  Sha256 h;
  uint8_t t[3] = {uint8_t(tag), uint8_t(l), uint8_t(m)};
  h.update(t, 3);
  put_u32(h, i); put_u32(h, j);
  for (int k = 0; k < m; ++k) { put_i16(h, st.mn[k]); put_i16(h, st.mx[k]); }
  h.update(D.data(), 32);
  return h.digest();
}
inline Hash leaf_digest(const int16_t* raw, size_t count) {  // all layers, layer-major, row-major
  Sha256 h;
  uint8_t t = 0x10;
  h.update(&t, 1);
  std::vector<uint8_t> buf(count * 2);
  for (size_t q = 0; q < count; ++q) { buf[2 * q] = uint8_t(uint16_t(raw[q])); buf[2 * q + 1] = uint8_t(uint16_t(raw[q]) >> 8); }
  h.update(buf.data(), buf.size());
  return h.digest();
}
inline Hash internal_digest(const Hash* ch) {
  Sha256 h;
  uint8_t t = 0x11;
  h.update(&t, 1);
  for (int c = 0; c < 4; ++c) h.update(ch[c].data(), 32);
  return h.digest();
}
inline Stats merge(const Stats* ch, int m) {
  Stats s;
  for (int k = 0; k < m; ++k) {
    s.mn[k] = std::min(std::min(ch[0].mn[k], ch[1].mn[k]), std::min(ch[2].mn[k], ch[3].mn[k]));
    s.mx[k] = std::max(std::max(ch[0].mx[k], ch[1].mx[k]), std::max(ch[2].mx[k], ch[3].mx[k]));
  }
  return s;
}

// ---------------------------------------------------------------- raster, pyramid, tree
struct Raster {
  int rows = 0, cols = 0, L = 0, n = 1, m = 0;
  std::vector<std::vector<int16_t>> v;  // per layer, n x n, padded with VOID
  int16_t at(int k, int r, int c) const { return v[k][size_t(r) * n + c]; }
};

Raster load_raster(const std::vector<std::string>& paths, int rows, int cols) {
  if (paths.empty() || paths.size() > size_t(MAXL)) throw Fail("1 to 4 layers");
  Raster R;
  R.rows = rows; R.cols = cols; R.m = int(paths.size());
  while (R.n < std::max(rows, cols)) { R.n <<= 1; ++R.L; }
  if (R.L > 16) throw Fail("grid side above 65536 cells is not supported");
  for (auto& path : paths) {
    std::vector<int16_t> layer(size_t(R.n) * R.n, VOID);
    std::ifstream f(path, std::ios::binary);
    if (!f) throw Fail("cannot open raster " + path);
    std::vector<int16_t> row(cols);
    for (int r = 0; r < rows; ++r) {
      f.read(reinterpret_cast<char*>(row.data()), std::streamsize(cols) * 2);
      if (!f) throw Fail("raster file too short: " + path);
      std::copy(row.begin(), row.end(), layer.begin() + size_t(r) * R.n);
    }
    R.v.push_back(std::move(layer));
  }
  return R;
}

struct Pyramid {
  int L = 0, m = 0;
  std::vector<std::vector<std::vector<int16_t>>> mn, mx;  // [layer][level], level l has side n >> l
  Stats get(int l, uint64_t i, uint64_t j) const {
    Stats s;
    size_t p = (i << (L - l)) + j;
    for (int k = 0; k < m; ++k) { s.mn[k] = mn[k][l][p]; s.mx[k] = mx[k][l][p]; }
    return s;
  }
};
Pyramid build_pyramid(const Raster& R) {
  Pyramid P;
  P.L = R.L; P.m = R.m;
  P.mn.resize(R.m); P.mx.resize(R.m);
  for (int k = 0; k < R.m; ++k) {
    auto& MN = P.mn[k]; auto& MX = P.mx[k];
    MN.resize(R.L + 1); MX.resize(R.L + 1);
    MN[0] = R.v[k]; MX[0] = R.v[k];
    for (int l = 1; l <= R.L; ++l) {
      size_t side = size_t(R.n) >> l, cs = side * 2;
      MN[l].resize(side * side); MX[l].resize(side * side);
      const auto& a = MN[l - 1]; const auto& b = MX[l - 1];
      for (size_t i = 0; i < side; ++i)
        for (size_t j = 0; j < side; ++j) {
          size_t p = 2 * i * cs + 2 * j;
          MN[l][i * side + j] = std::min(std::min(a[p], a[p + 1]), std::min(a[p + cs], a[p + cs + 1]));
          MX[l][i * side + j] = std::max(std::max(b[p], b[p + 1]), std::max(b[p + cs], b[p + cs + 1]));
        }
    }
  }
  return P;
}

struct Tree {
  int L = 0, b = 0, k = 1, m = 1;
  const Raster* R = nullptr;
  const Pyramid* P = nullptr;
  std::vector<std::vector<Hash>> h;  // h[l - b], side n >> l
  const Hash& gh(int l, uint64_t i, uint64_t j) const { return h[l - b][(i << (L - l)) + j]; }
  Hash root() const { return h[L - b][0]; }
  std::vector<int16_t> bucket(uint64_t i, uint64_t j) const {
    std::vector<int16_t> raw(size_t(m) * k * k);
    for (int q = 0; q < m; ++q)
      for (int r = 0; r < k; ++r)
        for (int c = 0; c < k; ++c) raw[(size_t(q) * k + r) * k + c] = R->at(q, int(i) * k + r, int(j) * k + c);
    return raw;
  }
  Hash digest(int l, uint64_t i, uint64_t j) const {
    if (l == b) { auto raw = bucket(i, j); return leaf_digest(raw.data(), raw.size()); }
    Hash ch[4] = {gh(l - 1, 2 * i, 2 * j), gh(l - 1, 2 * i, 2 * j + 1), gh(l - 1, 2 * i + 1, 2 * j), gh(l - 1, 2 * i + 1, 2 * j + 1)};
    return internal_digest(ch);
  }
};
Tree build_tree(const Raster& R, const Pyramid& P, int b) {
  if (b > R.L) b = R.L;
  Tree T;
  T.L = R.L; T.b = b; T.k = 1 << b; T.m = R.m; T.R = &R; T.P = &P;
  T.h.resize(R.L - b + 1);
  for (int l = b; l <= R.L; ++l) {
    size_t side = size_t(R.n) >> l;
    auto& H = T.h[l - b];
    H.resize(side * side);
    for (size_t i = 0; i < side; ++i)
      for (size_t j = 0; j < side; ++j)
        H[i * side + j] = node_hash(l == b ? 0 : 1, l, uint32_t(i), uint32_t(j), P.get(l, i, j), R.m, T.digest(l, i, j));
  }
  return T;
}

struct Manifest {
  int rows, cols, L, b, m;
  Hash root;
};

// ---------------------------------------------------------------- serialisation helpers
struct Writer {
  std::vector<uint8_t> out;
  void u8(uint8_t v) { out.push_back(v); }
  void i16(int16_t v) { out.push_back(uint8_t(uint16_t(v))); out.push_back(uint8_t(uint16_t(v) >> 8)); }
  void var(uint64_t v) { while (v >= 0x80) { out.push_back(uint8_t(v | 0x80)); v >>= 7; } out.push_back(uint8_t(v)); }
  void svar(int64_t v) { var((uint64_t(v) << 1) ^ uint64_t(v >> 63)); }
  void bytes(const uint8_t* p, size_t n) { out.insert(out.end(), p, p + n); }
  void stats(const Stats& s, int m) { for (int k = 0; k < m; ++k) { i16(s.mn[k]); i16(s.mx[k]); } }
  void pos(uint64_t k) {
    if (k == EXT) { u8(255); return; }
    u8(uint8_t(klev(k))); var(ki(k)); var(kj(k));
  }
};
struct Reader {
  const std::vector<uint8_t>& in;
  size_t p = 0;
  explicit Reader(const std::vector<uint8_t>& v) : in(v) {}
  void need(size_t n) { if (n > in.size() - p) throw Fail("truncated certificate"); }
  // A count read from the certificate, checked against the bytes left before anything is allocated:
  // every item takes at least min_bytes, so a larger count cannot be honest.
  uint64_t count(size_t min_bytes) {
    uint64_t n = var();
    if (n > (in.size() - p) / min_bytes) throw Fail("count exceeds certificate length");
    return n;
  }
  uint8_t u8() { need(1); return in[p++]; }
  int16_t i16() { need(2); uint16_t v = uint16_t(in[p] | (in[p + 1] << 8)); p += 2; return int16_t(v); }
  uint64_t var() {
    uint64_t v = 0;
    for (int s = 0; s < 64; s += 7) {
      uint8_t b = u8();
      v |= uint64_t(b & 0x7f) << s;
      if (!(b & 0x80)) return v;
    }
    throw Fail("bad varint");
  }
  int64_t svar() { uint64_t v = var(); return int64_t(v >> 1) ^ -int64_t(v & 1); }
  void bytes(uint8_t* d, size_t n) { need(n); std::memcpy(d, in.data() + p, n); p += n; }
  Stats stats(int m) {
    Stats s;
    for (int k = 0; k < m; ++k) { s.mn[k] = i16(); s.mx[k] = i16(); if (s.mn[k] > s.mx[k]) throw Fail("min above max"); }
    return s;
  }
  uint64_t pos(int L) {
    uint8_t l = u8();
    if (l == 255) return EXT;
    if (l > L) throw Fail("bad level");
    uint64_t i = var(), j = var();
    uint64_t side = 1ULL << (L - l);
    if (i >= side || j >= side) throw Fail("position out of range");
    return key(l, i, j);
  }
};

// ---------------------------------------------------------------- Merkle authentication (shared walk)
struct NodeVal {
  Stats st;
  Hash h;
};
// Walks the authenticated set bottom-up in a canonical order. `sib` supplies missing children
// (prover: from the tree, recording them; verifier: from the certificate stream).
template <class SibFn>
void auth_walk(std::map<uint64_t, NodeVal>& known, int b, int L, int m, SibFn sib) {
  for (int l = b; l < L; ++l) {
    std::set<uint64_t> parents;
    for (auto it = known.lower_bound(key(l, 0, 0)); it != known.end() && klev(it->first) == l; ++it)
      parents.insert(key(l + 1, ki(it->first) / 2, kj(it->first) / 2));
    for (uint64_t p : parents) {
      uint64_t pi = ki(p), pj = kj(p);
      Hash ch[4];
      Stats cs[4];
      for (int c = 0; c < 4; ++c) {
        uint64_t ck = key(l, 2 * pi + (c >> 1), 2 * pj + (c & 1));
        auto it = known.find(ck);
        NodeVal v = it != known.end() ? it->second : sib(ck);
        ch[c] = v.h; cs[c] = v.st;
      }
      Stats st = merge(cs, m);
      Hash h = node_hash(1, l + 1, uint32_t(pi), uint32_t(pj), st, m, internal_digest(ch));
      auto it = known.find(p);
      if (it != known.end()) {
        if (it->second.h != h) throw Fail("revealed node inconsistent with its children");
      } else {
        known[p] = {st, h};
      }
    }
  }
}

// ---------------------------------------------------------------- certificate
struct Cert {
  int32_t B = NEG;
  uint8_t kind = 0;  // 0 ring, 1 endpoint, 2 no witness needed (nothing exceeds B)
  std::vector<std::pair<uint64_t, std::vector<int16_t>>> raw;  // bucket key (level b) -> all layers' values
  struct Sum { uint64_t k; Stats st; Hash D; };
  std::vector<Sum> sums;
  std::vector<uint64_t> corridor, ring;
  std::vector<NodeVal> sibs;
};

std::vector<uint8_t> serialise(const Cert& c, int k, int m) {
  Writer w;
  const char magic[4] = {'V', 'C', 'L', '2'};
  w.bytes(reinterpret_cast<const uint8_t*>(magic), 4);
  w.u8(c.kind); w.svar(c.B);
  w.var(c.raw.size());
  for (auto& [bk, vals] : c.raw) { w.var(ki(bk)); w.var(kj(bk)); for (size_t q = 0; q < size_t(m) * k * k; ++q) w.i16(vals[q]); }
  w.var(c.sums.size());
  for (auto& s : c.sums) { w.pos(s.k); w.stats(s.st, m); w.bytes(s.D.data(), 32); }
  w.var(c.corridor.size());
  for (auto k2 : c.corridor) w.pos(k2);
  w.var(c.ring.size());
  for (auto k2 : c.ring) w.pos(k2);
  w.var(c.sibs.size());
  for (auto& s : c.sibs) { w.stats(s.st, m); w.bytes(s.h.data(), 32); }
  return w.out;
}

// ---------------------------------------------------------------- verifier
struct Verdict {
  bool ok;
  int32_t B;
  std::string why;
};

Verdict verify(const Manifest& M, const Field& F, const std::vector<uint8_t>& bytes, int sr, int sc, int ur, int uc) {
  try {
    int L = M.L, b = M.b, k = 1 << b, m = M.m;
    if (F.m != m) throw Fail("field and manifest disagree on the number of layers");
    int64_t N = (int64_t(1) << L) * S;
    if (sr < 0 || sc < 0 || ur < 0 || uc < 0 || sr >= M.rows || ur >= M.rows || sc >= M.cols || uc >= M.cols) throw Fail("query outside raster");
    Reader rd(bytes);
    char magic[4];
    rd.bytes(reinterpret_cast<uint8_t*>(magic), 4);
    if (std::memcmp(magic, "VCL2", 4)) throw Fail("bad magic");
    uint8_t kind = rd.u8();
    int64_t B64 = rd.svar();
    if (kind > 2 || B64 < NEG || B64 > INT32_MAX) throw Fail("bad header");
    int32_t B = int32_t(B64);
    std::map<uint64_t, NodeVal> known;
    std::map<uint64_t, std::vector<int16_t>> raw;
    size_t per = size_t(m) * k * k;
    uint64_t nraw = rd.count(2 + 2 * per);
    uint64_t side_b = 1ULL << (L - b);
    for (uint64_t q = 0; q < nraw; ++q) {
      uint64_t i = rd.var(), j = rd.var();
      if (i >= side_b || j >= side_b) throw Fail("bucket out of range");
      std::vector<int16_t> v(per);
      for (auto& x : v) x = rd.i16();
      Stats st;
      for (int z = 0; z < m; ++z) {
        auto first = v.begin() + ptrdiff_t(size_t(z) * k * k), last = first + ptrdiff_t(k * k);
        st.mn[z] = *std::min_element(first, last); st.mx[z] = *std::max_element(first, last);
      }
      uint64_t bk = key(b, i, j);
      if (known.count(bk)) throw Fail("duplicate bucket");
      known[bk] = {st, node_hash(0, b, uint32_t(i), uint32_t(j), st, m, leaf_digest(v.data(), v.size()))};
      raw[bk] = std::move(v);
    }
    uint64_t nsum = rd.count(1 + 4 * size_t(m) + 32);
    for (uint64_t q = 0; q < nsum; ++q) {
      uint64_t sk = rd.pos(L);
      if (sk == EXT || klev(sk) < b) throw Fail("summary below bucket level");
      Stats st = rd.stats(m);
      Hash D;
      rd.bytes(D.data(), 32);
      if (known.count(sk)) throw Fail("duplicate summary");
      known[sk] = {st, node_hash(klev(sk) == b ? 0 : 1, klev(sk), uint32_t(ki(sk)), uint32_t(kj(sk)), st, m, D)};
    }
    std::vector<uint64_t> corridor(rd.count(1));
    for (auto& x : corridor) { x = rd.pos(L); if (x == EXT) throw Fail("exterior in corridor"); }
    std::vector<uint64_t> ring(rd.count(1));
    for (auto& x : ring) x = rd.pos(L);
    uint64_t nsib = rd.count(4 * size_t(m) + 32);
    uint64_t used = 0;
    auto sib = [&](uint64_t) -> NodeVal {
      if (used >= nsib) throw Fail("too few sibling hashes");
      ++used;
      NodeVal v;
      v.st = rd.stats(m);
      rd.bytes(v.h.data(), 32);
      return v;
    };
    if (known.empty()) throw Fail("nothing revealed");
    auth_walk(known, b, L, m, sib);
    if (used != nsib) throw Fail("unused sibling hashes");
    if (rd.p != bytes.size()) throw Fail("trailing bytes");
    auto rt = known.find(key(L, 0, 0));
    if (rt == known.end() || rt->second.h != M.root) throw Fail("root mismatch");

    // authenticated stats of a block: a revealed or computed node, or a sub-block of a raw bucket
    auto stats = [&](uint64_t pk) -> Stats {
      int l = klev(pk);
      if (l >= b) {
        auto it = known.find(pk);
        if (it == known.end()) throw Fail("block not authenticated");
        return it->second.st;
      }
      uint64_t bi = ki(pk) >> (b - l), bj = kj(pk) >> (b - l);
      auto it = raw.find(key(b, bi, bj));
      if (it == raw.end()) throw Fail("bucket of small block not revealed");
      int s = 1 << l;
      int r0 = int((ki(pk) << l) - (bi << b)), c0 = int((kj(pk) << l) - (bj << b));
      Stats st;
      for (int z = 0; z < m; ++z) {
        st.mn[z] = 32767; st.mx[z] = VOID;
        for (int r = r0; r < r0 + s; ++r)
          for (int c = c0; c < c0 + s; ++c) {
            int16_t v = it->second[(size_t(z) * k + r) * k + c];
            st.mn[z] = std::min(st.mn[z], v); st.mx[z] = std::max(st.mx[z], v);
          }
      }
      return st;
    };
    auto contains = [&](uint64_t pk, int r, int c) {
      int l = klev(pk);
      return (uint64_t(r) >> l) == ki(pk) && (uint64_t(c) >> l) == kj(pk);
    };

    // connected at every t <= B
    if (B > NEG) {
      if (corridor.empty()) throw Fail("empty corridor");
      if (!contains(corridor.front(), sr, sc) || !contains(corridor.back(), ur, uc)) throw Fail("corridor does not join s and u");
      for (size_t q = 0; q < corridor.size(); ++q) {
        if (F.lo(stats(corridor[q])) < B) throw Fail("corridor block below B");
        if (q) {
          Pt p; bool seg;
          if (!contact(rect_of(corridor[q - 1]), rect_of(corridor[q]), p, seg) || !seg) throw Fail("corridor blocks not edge-adjacent");
        }
      }
    } else if (!corridor.empty()) {
      throw Fail("corridor given for an unreachable pair");
    }
    // disconnected at every t > B
    if (kind == 2) {
      if (F.hi(rt->second.st) > B) throw Fail("no-witness claim but values above B exist");
    } else if (kind == 1) {
      if (ring.size() != 1 || ring[0] == EXT) throw Fail("endpoint witness must be one block");
      if (!contains(ring[0], sr, sc) && !contains(ring[0], ur, uc)) throw Fail("endpoint block contains neither endpoint");
      if (F.hi(stats(ring[0])) > B) throw Fail("endpoint block active above B");
    } else {
      if (ring.size() < 2) throw Fail("ring too short");
      Gamma g(sr, sc, ur, uc);
      int parity = 0;
      for (size_t q = 0; q < ring.size(); ++q) {
        uint64_t a = ring[q], c = ring[(q + 1) % ring.size()];
        if (a != EXT && F.hi(stats(a)) > B) throw Fail("ring block active above B");
        int p = step_parity(a, c, g, N);
        if (p < 0) throw Fail("ring step invalid or degenerate");
        parity ^= p;
      }
      if (!parity) throw Fail("ring does not separate s and u");
    }
    return {true, B, ""};
  } catch (const Fail& e) {
    return {false, NEG, e.what()};
  }
}

// ---------------------------------------------------------------- prover
}
#include "ring_planar.h"
namespace vcl {
struct Prover {
  const Raster& R;
  const Pyramid& P;
  const Tree& T;
  const Field& F;
  int cap;
  int32_t B = NEG;

  int32_t cell(int r, int c) const { return F.lo(P.get(0, uint64_t(r), uint64_t(c))); }  // exact at cell level
  // maximal block containing cell (r, c) that is fully active at B (high) or fully inactive above B (low)
  uint64_t high_block(int r, int c) const {
    int l = 0;
    while (l < cap && l < R.L && F.lo(P.get(l + 1, uint64_t(r) >> (l + 1), uint64_t(c) >> (l + 1))) >= B) ++l;
    return key(l, uint64_t(r) >> l, uint64_t(c) >> l);
  }
  uint64_t low_block(int r, int c) const {
    int l = 0;
    while (l < cap && l < R.L && F.hi(P.get(l + 1, uint64_t(r) >> (l + 1), uint64_t(c) >> (l + 1))) <= B) ++l;
    return key(l, uint64_t(r) >> l, uint64_t(c) >> l);
  }

  // Ring roots (Corollary 1): with VCL_RING_ROOTS=path the ring search starts only from the maximal low blocks
  // that contain cells of the widest path at exactly B. Every odd ring contains one of them, so the ring found
  // has the same (minimum) number of blocks; only the choice among equally short rings can differ.
  const bool path_roots = [] { const char* e = std::getenv("VCL_RING_ROOTS"); return e && std::string(e) == "path"; }();
  std::vector<uint32_t> wpath;  // widest path, cell indices from u back to s (filled only when path_roots)

  int32_t widest(int sr, int sc, int ur, int uc) {
    size_t n = size_t(R.n);
    size_t s = size_t(sr) * n + sc, u = size_t(ur) * n + uc;
    int32_t vs = cell(sr, sc);
    wpath.clear();
    if (vs == NEG || cell(ur, uc) == NEG) return NEG;
    std::vector<int32_t> best(n * n, NEG);
    std::vector<uint32_t> pred;
    if (path_roots) pred.assign(n * n, UINT32_MAX);
    std::vector<std::pair<int32_t, uint32_t>> heap;
    auto cmp = [](const std::pair<int32_t, uint32_t>& a, const std::pair<int32_t, uint32_t>& b2) { return a.first < b2.first; };
    best[s] = vs;
    heap.push_back({vs, uint32_t(s)});
    while (!heap.empty()) {
      std::pop_heap(heap.begin(), heap.end(), cmp);
      auto [cur, x] = heap.back();
      heap.pop_back();
      if (best[x] != cur) continue;
      if (x == u) {
        if (path_roots) for (uint32_t y = uint32_t(u); ; y = pred[y]) { wpath.push_back(y); if (y == uint32_t(s)) break; }
        return cur;
      }
      size_t r = x / n, c = x % n;
      size_t nb[4]; int q = 0;
      if (r > 0) nb[q++] = x - n;
      if (r + 1 < n) nb[q++] = x + n;
      if (c > 0) nb[q++] = x - 1;
      if (c + 1 < n) nb[q++] = x + 1;
      for (int z = 0; z < q; ++z) {
        int32_t v = cell(int(nb[z] / n), int(nb[z] % n));
        if (v == NEG) continue;
        int32_t cand = std::min(cur, v);
        if (cand > best[nb[z]]) { best[nb[z]] = cand; if (path_roots) pred[nb[z]] = uint32_t(x); heap.push_back({cand, uint32_t(nb[z])}); std::push_heap(heap.begin(), heap.end(), cmp); }
      }
    }
    return NEG;
  }

  template <class Fn>
  void side_cells(uint64_t k, bool corners, Fn f) const {
    int l = klev(k);
    int64_t s = int64_t(1) << l, r0 = int64_t(ki(k)) * s, c0 = int64_t(kj(k)) * s, n = R.n;
    for (int64_t t = 0; t < s; ++t) {
      if (r0 > 0) f(int(r0 - 1), int(c0 + t));
      if (r0 + s < n) f(int(r0 + s), int(c0 + t));
      if (c0 > 0) f(int(r0 + t), int(c0 - 1));
      if (c0 + s < n) f(int(r0 + t), int(c0 + s));
    }
    if (corners) {
      if (r0 > 0 && c0 > 0) f(int(r0 - 1), int(c0 - 1));
      if (r0 > 0 && c0 + s < n) f(int(r0 - 1), int(c0 + s));
      if (r0 + s < n && c0 > 0) f(int(r0 + s), int(c0 - 1));
      if (r0 + s < n && c0 + s < n) f(int(r0 + s), int(c0 + s));
    }
  }

  std::vector<uint64_t> corridor(int sr, int sc, int ur, int uc) const {
    uint64_t a = high_block(sr, sc), z = high_block(ur, uc);
    std::unordered_map<uint64_t, uint64_t> prev;
    std::vector<uint64_t> q{a};
    prev[a] = a;
    for (size_t h = 0; h < q.size() && !prev.count(z); ++h) {
      uint64_t x = q[h];
      side_cells(x, false, [&](int r, int c) {
        if (cell(r, c) < B) return;
        uint64_t y = high_block(r, c);
        if (!prev.count(y)) { prev[y] = x; q.push_back(y); }
      });
    }
    if (!prev.count(z)) throw Fail("prover: corridor not found");
    std::vector<uint64_t> path{z};
    while (path.back() != a) path.push_back(prev[path.back()]);
    std::reverse(path.begin(), path.end());
    return path;
  }

  // minimum odd-crossing closed walk of low blocks (exact BFS in the parity-doubled graph)
  // Optional: with VCL_RING_BUDGET=1 the ring search hands over to the planar divide and conquer (ring_planar.h) after
  // 1 * (padded cells) edge scans, so its worst case is O(V log V). 0 hands over at once, unset or negative never.
  const double ring_budget = [] { const char* e = std::getenv("VCL_RING_BUDGET"); return e ? std::atof(e) : -1.0; }();
  mutable double scans = 0; mutable bool switched = false;
  std::vector<uint64_t> ring(int sr, int sc, int ur, int uc) const {
    scans = 0; switched = false;
    if (ring_budget == 0) { switched = true; return ring_planar(sr, sc, ur, uc); }
    Gamma g(sr, sc, ur, uc);
    int64_t N = int64_t(R.n) * S;
    std::unordered_map<uint64_t, std::vector<std::pair<uint64_t, int>>> adj;
    auto low = [&](int r, int c) { return cell(r, c) <= B || cell(r, c) == NEG; };
    auto neighbours = [&](uint64_t x) -> const std::vector<std::pair<uint64_t, int>>& {
      auto it = adj.find(x);
      if (it != adj.end()) return it->second;
      std::vector<std::pair<uint64_t, int>> out;
      std::unordered_set<uint64_t> seen;
      side_cells(x, true, [&](int r, int c) {
        if (!low(r, c)) return;
        uint64_t y = low_block(r, c);
        if (y == x || !seen.insert(y).second) return;
        int p = step_parity(x, y, g, N);
        if (p >= 0) out.push_back({y, p});
      });
      Rect rx = rect_of(x);
      if (rx.r0 == 0 || rx.c0 == 0 || rx.r1 == N || rx.c1 == N) {
        int p = step_parity(x, EXT, g, N);
        if (p >= 0) out.push_back({EXT, p});
      }
      return adj.emplace(x, std::move(out)).first->second;
    };
    std::vector<std::pair<uint64_t, int>> ext_adj;
    {
      std::unordered_set<uint64_t> seen;
      int n = R.n;
      auto add = [&](int r, int c) {
        if (!low(r, c)) return;
        uint64_t y = low_block(r, c);
        if (!seen.insert(y).second) return;
        int p = step_parity(EXT, y, g, N);
        if (p >= 0) ext_adj.push_back({y, p});
      };
      for (int t = 0; t < n; ++t) { add(0, t); add(n - 1, t); add(t, 0); add(t, n - 1); }
    }
    auto nbrs = [&](uint64_t x) -> const std::vector<std::pair<uint64_t, int>>& { return x == EXT ? ext_adj : neighbours(x); };

    // Every odd closed walk uses an odd edge, and an odd edge's polyline meets Gamma inside one of its two
    // blocks, which therefore contains or touches a cell on Gamma: scanning those blocks finds every odd edge.
    std::vector<uint64_t> cands;
    if (path_roots && !wpath.empty()) {
      std::unordered_set<uint64_t> seen;
      size_t n = size_t(R.n);
      for (auto it = wpath.rbegin(); it != wpath.rend(); ++it) {
        int r = int(*it / n), c = int(*it % n);
        if (cell(r, c) != B) continue;
        uint64_t k = low_block(r, c);
        if (seen.insert(k).second) cands.push_back(k);
      }
    } else {
      std::unordered_set<uint64_t> seen;
      auto consider = [&](uint64_t x) {
        if (!seen.insert(x).second) return;
        for (auto& e : nbrs(x)) if (e.second) { cands.push_back(x); return; }
      };
      auto visit = [&](int rr, int cc) {
        for (int dr = -1; dr <= 1; ++dr)
          for (int dc = -1; dc <= 1; ++dc) {
            int y = rr + dr, x = cc + dc;
            if (y < 0 || x < 0 || y >= R.n || x >= R.n || !low(y, x)) continue;
            consider(low_block(y, x));
          }
      };
      int r = sr, c = sc;
      visit(r, c);
      while (c != uc) { c += (uc > c) ? 1 : -1; visit(r, c); }
      while (r != ur) { r += (ur > r) ? 1 : -1; visit(r, c); }
      for (auto& e : ext_adj) if (e.second) { cands.push_back(EXT); break; }
    }
    // Blocks get dense ids so the per-candidate BFS runs on arrays with generation stamps instead of hash maps.
    std::unordered_map<uint64_t, int> id_of;
    std::vector<uint64_t> key_of;
    std::vector<std::vector<std::pair<int, int>>> A;  // adjacency by id, filled on first expansion
    std::vector<char> expanded, excluded;
    std::vector<uint32_t> stamp[2];
    std::vector<int> dist[2], prev[2];
    auto id = [&](uint64_t k) {
      auto it = id_of.find(k);
      if (it != id_of.end()) return it->second;
      int i = int(key_of.size());
      id_of.emplace(k, i); key_of.push_back(k); A.emplace_back(); expanded.push_back(0); excluded.push_back(0);
      for (int z = 0; z < 2; ++z) { stamp[z].push_back(0); dist[z].push_back(0); prev[z].push_back(-1); }
      return i;
    };
    auto adjacency = [&](int i) -> const std::vector<std::pair<int, int>>& {
      if (!expanded[i]) {
        std::vector<std::pair<int, int>> out;
        for (auto& [y, p] : nbrs(key_of[i])) out.push_back({id(y), p});
        A[i] = std::move(out); expanded[i] = 1;
      }
      return A[i];
    };
    // Skipping earlier candidates is exact: an odd closed walk through an earlier candidate v' is no shorter than
    // the shortest one through v', which the search from v' already found, so it cannot beat the current best.
    const bool skip_done = !std::getenv("VCL_RING_NOSKIP");
    size_t best = SIZE_MAX;
    std::vector<uint64_t> best_walk;
    uint32_t gen = 0;
    std::vector<std::pair<int, int>> q;
    for (uint64_t vk : cands) {
      int v = id(vk);
      ++gen;
      q.clear(); q.push_back({v, 0});
      stamp[0][v] = gen; dist[0][v] = 0; prev[0][v] = -1;
      bool found = false;
      for (size_t h = 0; h < q.size() && !found; ++h) {
        auto [x, px] = q[h];
        size_t d = size_t(dist[px][x]);
        if (d + 1 >= best) break;
        const auto& ax = adjacency(x);
        scans += double(ax.size());
        if (ring_budget > 0 && scans > ring_budget * double(R.n) * double(R.n)) { switched = true; return ring_planar(sr, sc, ur, uc); }
        for (size_t e = 0; e < ax.size(); ++e) {
          auto [y, p] = ax[e];
          if (skip_done && excluded[y]) continue;
          int py = px ^ p;
          if (stamp[py][y] == gen) continue;
          stamp[py][y] = gen; dist[py][y] = int(d + 1); prev[py][y] = x;
          if (y == v && py == 1) { found = true; break; }
          q.push_back({y, py});
        }
      }
      if (skip_done) excluded[v] = 1;
      if (!found) continue;
      size_t len = size_t(dist[1][v]);
      if (len >= best) continue;
      std::vector<uint64_t> walk;
      int x = v, px = 1;
      do {
        walk.push_back(key_of[x]);
        int y = prev[px][x];
        int p = -1;
        for (auto& [z, pz] : adjacency(y)) if (z == x) { p = pz; break; }
        px ^= p; x = y;
      } while (!(x == v && px == 0));
      std::reverse(walk.begin(), walk.end());
      best = len; best_walk = walk;
    }
    if (best_walk.empty()) throw Fail("prover: no separating ring found");
    return best_walk;
  }

  std::vector<uint64_t> ring_planar(int sr, int sc, int ur, int uc, PlanarRing* out = nullptr) const {
    PlanarRing own;
    PlanarRing& R2 = out ? *out : own;
    R2.build_and_solve(R.n, R.L, cap, [&](int l, uint64_t i, uint64_t j) { return F.hi(P.get(l, i, j)) <= B; }, Gamma(sr, sc, ur, uc));
    if (R2.best_ring.empty()) throw Fail("prover: no separating ring found");
    return R2.best_ring;
  }

  Cert prove(int sr, int sc, int ur, int uc) {
    Cert C;
    B = widest(sr, sc, ur, uc);
    C.B = B;
    if (B > NEG) C.corridor = corridor(sr, sc, ur, uc);
    int32_t top = F.hi(P.get(R.L, 0, 0));
    int32_t fs = cell(sr, sc), fu = cell(ur, uc);
    if (B > NEG && top <= B) {
      C.kind = 2;
    } else if (fs == B || fu == B || fs == NEG || fu == NEG) {
      C.kind = 1;
      C.ring = {(fs == B || fs == NEG) ? low_block(sr, sc) : low_block(ur, uc)};
    } else {
      C.kind = 0;
      try {
        C.ring = ring(sr, sc, ur, uc);
      } catch (const Fail&) {
        // A defensive fallback to the cell ring. By Theorem 3 and Lemma 2 of the paper, a ring of maximal blocks always exists and
        // passes the verifier's checks, so this is never needed.
        int saved = cap;
        cap = 0;
        C.ring = ring(sr, sc, ur, uc);
        cap = saved;
      }
    }
    std::set<uint64_t> rawset, sumset;
    auto need = [&](uint64_t k) {
      if (k == EXT) return;
      int l = klev(k);
      if (l < T.b) rawset.insert(key(T.b, ki(k) >> (T.b - l), kj(k) >> (T.b - l)));
      else sumset.insert(k);
    };
    for (auto k : C.corridor) need(k);
    for (auto k : C.ring) need(k);
    if (C.kind == 2) sumset.insert(key(R.L, 0, 0));
    for (auto k : rawset) sumset.erase(k);
    std::map<uint64_t, NodeVal> known;
    for (auto bk : rawset) {
      C.raw.push_back({bk, T.bucket(ki(bk), kj(bk))});
      known[bk] = {P.get(T.b, ki(bk), kj(bk)), T.gh(T.b, ki(bk), kj(bk))};
    }
    for (auto sk : sumset) {
      int l = klev(sk);
      C.sums.push_back({sk, P.get(l, ki(sk), kj(sk)), T.digest(l, ki(sk), kj(sk))});
      known[sk] = {P.get(l, ki(sk), kj(sk)), T.gh(l, ki(sk), kj(sk))};
    }
    auth_walk(known, T.b, T.L, T.m, [&](uint64_t ck) {
      NodeVal v{P.get(klev(ck), ki(ck), kj(ck)), T.gh(klev(ck), ki(ck), kj(ck))};
      C.sibs.push_back(v);
      return v;
    });
    return C;
  }
};

// ---------------------------------------------------------------- CLI
std::string hex(const Hash& h) {
  static const char* d = "0123456789abcdef";
  std::string s;
  for (auto c : h) { s += d[c >> 4]; s += d[c & 15]; }
  return s;
}
Hash unhex(const std::string& s) {
  Hash h{};
  if (s.size() != 64) throw Fail("bad hash hex");
  for (int i = 0; i < 32; ++i) h[i] = uint8_t(std::stoi(s.substr(2 * i, 2), nullptr, 16));
  return h;
}
int parse_cap(const std::string& s, int L, int b) {
  if (s == "block") return L;
  if (s == "tile") return b;
  if (s == "cell") return 0;
  return std::atoi(s.c_str());
}
// field spec "w0,w1,...;c;mask", e.g. "1" (single layer), "1,-1;0;-1" (A - C), "0,-1,1;0;2" (layer 1 negated, masked by layer 2)
Field parse_field(const std::string& spec, int m) {
  Field F;
  F.m = m;
  for (int k = 0; k < MAXL; ++k) F.w[k] = 0;
  std::string ws = spec, rest;
  size_t p = spec.find(';');
  if (p != std::string::npos) { ws = spec.substr(0, p); rest = spec.substr(p + 1); }
  int k = 0;
  size_t a = 0;
  while (a <= ws.size() && k < MAXL) {
    size_t e = ws.find(',', a);
    if (e == std::string::npos) e = ws.size();
    F.w[k++] = std::atoi(ws.substr(a, e - a).c_str());
    a = e + 1;
  }
  if (k != m) throw Fail("field spec must give one weight per layer");
  if (!rest.empty()) {
    size_t q = rest.find(';');
    F.c = std::atoi(rest.substr(0, q).c_str());
    if (q != std::string::npos) F.mask = std::atoi(rest.substr(q + 1).c_str());
  }
  if (F.mask >= m) throw Fail("mask layer out of range");
  if (F.mask >= 0) F.w[F.mask] = 0;
  // Supported domain: every value of f, and every interval bound, fits in int32 without clamping.
  // Valid cells hold -32767..32767 and VOID is -32768, so |f| <= |c| + 32768 * sum|w| suffices.
  int64_t span = std::llabs(int64_t(F.c));
  for (int z = 0; z < m; ++z) span += 32768LL * std::llabs(int64_t(F.w[z]));
  if (span >= int64_t(INT32_MAX) - 1) throw Fail("field weights and offset exceed the supported range");
  return F;
}
double ms_since(std::chrono::steady_clock::time_point t) {
  return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t).count();
}

}  // namespace vcl

namespace vcl {
// Block lists of a certificate as JSON, for figures and for zk_wrap: [level, i, j], exterior = [-1].
void dump_blocks(const std::string& path, const Cert& C, size_t bytes) {
  FILE* df = fopen(path.c_str(), "w");
  if (!df) throw Fail("cannot write the block list");
  auto list = [&](const std::vector<uint64_t>& v) {
    fprintf(df, "[");
    for (size_t q = 0; q < v.size(); ++q) {
      if (v[q] == EXT) fprintf(df, "%s[-1]", q ? "," : "");
      else fprintf(df, "%s[%d,%llu,%llu]", q ? "," : "", klev(v[q]), (unsigned long long)ki(v[q]), (unsigned long long)kj(v[q]));
    }
    fprintf(df, "]");
  };
  fprintf(df, "{\"B\":%d,\"kind\":%d,\"bytes\":%zu,\"corridor\":", C.B, C.kind, bytes);
  list(C.corridor);
  fprintf(df, ",\"ring\":");
  list(C.ring);
  fprintf(df, "}\n");
  fclose(df);
}
}  // namespace vcl

int main(int argc, char** argv) {
  using namespace vcl;
  try {
    if (argc < 2) throw Fail("usage: see header of vcl_native.cpp");
    std::string cmd = argv[1];
    if (cmd == "verify") {
      if (argc != 9) throw Fail("verify <manifest> <cert> <field> sr sc ur uc");
      std::ifstream mf(argv[2]);
      Manifest M;
      std::string rh;
      mf >> M.rows >> M.cols >> M.L >> M.b >> M.m >> rh;
      M.root = unhex(rh);
      Field F = parse_field(argv[4], M.m);
      std::ifstream cf(argv[3], std::ios::binary);
      std::vector<uint8_t> bytes((std::istreambuf_iterator<char>(cf)), std::istreambuf_iterator<char>());
      Verdict v = verify(M, F, bytes, atoi(argv[5]), atoi(argv[6]), atoi(argv[7]), atoi(argv[8]));
      if (v.ok) printf("ACCEPT %d\n", v.B); else printf("REJECT %s\n", v.why.c_str());
      return v.ok ? 0 : 3;
    }
    if (cmd != "bench" && cmd != "prove") throw Fail("unknown command");
    // bench <rows> <cols> <b> <cap> <field> <pairs.txt> <layer.i16>...
    // prove <rows> <cols> <b> <cap> <field> sr sc ur uc <manifest.out> <cert.out> <layer.i16>...
    int first_layer = cmd == "bench" ? 8 : 13;
    if (argc <= first_layer) throw Fail("missing arguments");
    int rows = atoi(argv[2]), cols = atoi(argv[3]), b = atoi(argv[4]);
    std::vector<std::string> layers(argv + first_layer, argv + argc);
    auto t0 = std::chrono::steady_clock::now();
    Raster R = load_raster(layers, rows, cols);
    double t_load = ms_since(t0);
    t0 = std::chrono::steady_clock::now();
    Pyramid P = build_pyramid(R);
    double t_pyr = ms_since(t0);
    t0 = std::chrono::steady_clock::now();
    Tree T = build_tree(R, P, b);
    double t_tree = ms_since(t0);
    b = T.b;
    int cap = parse_cap(argv[5], R.L, b);
    Field F = parse_field(argv[6], R.m);
    Manifest M{rows, cols, R.L, b, R.m, T.root()};
    size_t hash_nodes = 0;
    for (auto& lv : T.h) hash_nodes += lv.size();
    if (cmd == "prove") {
      Prover pr{R, P, T, F, cap};
      Cert C = pr.prove(atoi(argv[7]), atoi(argv[8]), atoi(argv[9]), atoi(argv[10]));
      auto bytes = serialise(C, T.k, T.m);
      FILE* mf = fopen(argv[11], "w");
      fprintf(mf, "%d %d %d %d %d %s\n", M.rows, M.cols, M.L, M.b, M.m, hex(M.root).c_str());
      fclose(mf);
      FILE* cf = fopen(argv[12], "wb");
      fwrite(bytes.data(), 1, bytes.size(), cf);
      fclose(cf);
      printf("B %d kind %d bytes %zu corridor %zu ring %zu\n", C.B, C.kind, bytes.size(), C.corridor.size(), C.ring.size());
      if (const char* dump = std::getenv("VCL_DUMP")) dump_blocks(dump, C, bytes.size());
      return 0;
    }
    printf("{\"header\":true,\"rows\":%d,\"cols\":%d,\"L\":%d,\"b\":%d,\"m\":%d,\"cap\":%d,\"load_ms\":%.1f,\"pyramid_ms\":%.1f,"
           "\"tree_ms\":%.1f,\"hash_nodes\":%zu,\"hash_bytes\":%zu,\"raster_bytes\":%zu,\"root\":\"%s\"}\n",
           rows, cols, R.L, b, R.m, cap, t_load, t_pyr, t_tree, hash_nodes, hash_nodes * (32 + 4 * size_t(R.m)),
           size_t(rows) * cols * 2 * R.m, hex(M.root).c_str());
    std::ifstream pf(argv[7]);
    int sr, sc, ur, uc, nth = 0;
    while (pf >> sr >> sc >> ur >> uc) {
      ++nth;
      Prover pr{R, P, T, F, cap};
      auto t1 = std::chrono::steady_clock::now();
      std::string err;
      Cert C;
      try { C = pr.prove(sr, sc, ur, uc); } catch (const Fail& e) { err = e.what(); }
      double tp = ms_since(t1);
      if (!err.empty()) {
        printf("{\"s\":[%d,%d],\"u\":[%d,%d],\"error\":\"%s\"}\n", sr, sc, ur, uc, err.c_str());
        fflush(stdout);
        continue;
      }
      auto bytes = serialise(C, T.k, T.m);
      auto t2 = std::chrono::steady_clock::now();
      Verdict v = verify(M, F, bytes, sr, sc, ur, uc);
      double tv = ms_since(t2);
      printf("{\"s\":[%d,%d],\"u\":[%d,%d],\"B\":%d,\"kind\":%d,\"corridor\":%zu,\"ring\":%zu,\"raw\":%zu,\"sums\":%zu,"
             "\"sibs\":%zu,\"bytes\":%zu,\"prove_ms\":%.2f,\"verify_ms\":%.3f,\"ok\":%s,\"why\":\"%s\"}\n",
             sr, sc, ur, uc, C.B, C.kind, C.corridor.size(), C.ring.size(), C.raw.size(), C.sums.size(), C.sibs.size(),
             bytes.size(), tp, tv, v.ok && v.B == C.B ? "true" : "false", v.why.c_str());
      fflush(stdout);
      if (const char* dir = std::getenv("VCL_DUMP")) dump_blocks(std::string(dir) + "/" + std::to_string(nth) + ".json", C, bytes.size());
    }
    return 0;
  } catch (const std::exception& e) {
    fprintf(stderr, "error: %s\n", e.what());
    return 2;
  }
}
