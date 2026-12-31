// Shortest ring in O(V + M log n) (Corollary 2 of the paper, proof in Section S10 of the supplementary results).
// The method is Reif's divide and conquer for planar minimum cuts (SIAM J. Comput. 1983) with breadth-first search, run over
// the crossings of the reference walk on a planar graph: its nodes are the M maximal low blocks, their contact points, and
// the exterior. vcl_native.cpp includes this file and uses it only when VCL_RING_BUDGET is set.
#pragma once
namespace vcl {
struct PlanarRing {
  struct Edge { int to; int rev; int8_t sgn; int8_t par; int g0, g1; };   // half-edge; g0,g1: ranks of its crossings with Gamma (-1: none)
  struct Graph {                                              // nodes with half-edges in rotation order (CSR)
    std::vector<int> off; std::vector<Edge> e; std::vector<int> name; std::vector<uint8_t> bd;  // bd bit0 inner, bit1 outer boundary
    int size() const { return int(name.size()); }
  };
  struct Cand { int rank, h, x; };                            // crossing rank, half-edge, its tail node
  std::vector<uint64_t> key_of;                               // node name -> block key or EXT (0 for contacts)
  std::vector<uint8_t> is_block;
  size_t best = SIZE_MAX; std::vector<uint64_t> best_ring;
  uint64_t work = 0; int max_depth = 0, regions = 0, bases = 0; std::vector<uint64_t> level_nodes; size_t H_nodes = 0, H_edges = 0;

  static int side_sign(Pt P, Pt Q, const Gamma& g, bool horizontal) {  // sign of cross(Gamma direction, PQ) with x right, y down
    if (horizontal) return (g.hx1 > g.hx0 ? 1 : -1) * (Q.y > P.y ? 1 : -1);
    return (g.vy1 > g.vy0 ? 1 : -1) * (Q.x > P.x ? -1 : 1);
  }

  std::vector<int> dist, prv, prvh;                           // BFS arrays of the current part, two entries per node
  void solve(Graph G, std::vector<Cand> C, int depth) {
    ++regions; max_depth = std::max(max_depth, depth);
    if (int(level_nodes.size()) <= depth) level_nodes.resize(depth + 1);
    level_nodes[depth] += G.size();
    int n = G.size();
    dist.assign(2 * size_t(n), -1); prv.assign(2 * size_t(n), -1); prvh.assign(2 * size_t(n), -1);
    int pinch = -1;
    for (int v = 0; v < n; ++v) if (G.bd[v] == 3) { pinch = v; break; }
    std::vector<int> q;
    auto bfs = [&](int x) {   // shortest path (x,0) -> (x,1); visited nodes stay marked
      q.clear(); q.push_back(2 * x); dist[2 * x] = 0;
      for (size_t i = 0; i < q.size(); ++i) {
        int a = q[i], v = a >> 1, p = a & 1;
        for (int h = G.off[v]; h < G.off[v + 1]; ++h) {
          ++work;
          int b = 2 * G.e[h].to + (p ^ G.e[h].par);
          if (dist[b] >= 0) continue;
          dist[b] = dist[a] + 1; prv[b] = a; prvh[b] = h; q.push_back(b);
          if (b == 2 * x + 1) return true;
        }
      }
      return false;
    };
    std::vector<int> cyc;                                    // half-edges of the simple odd cycle, in order
    auto extract = [&](int x) {
      std::vector<int> path;                                 // doubled nodes from (x,0) to (x,1)
      for (int a = 2 * x + 1; a != 2 * x; a = prv[a]) path.push_back(a);
      path.push_back(2 * x); std::reverse(path.begin(), path.end());
      std::vector<int> at(n, -1);                            // first position of a node on the path
      for (int i = 0; i < int(path.size()); ++i) {
        int& f = at[path[i] >> 1];
        if (f >= 0) { cyc.clear(); for (int j = f + 1; j <= i; ++j) cyc.push_back(prvh[path[j]]); break; }
        f = i;
      }
      if (cyc.empty()) throw Fail("planar ring: no simple cycle");
      size_t len = cyc.size();                               // even: blocks and contacts alternate
      if (len / 2 < best) {
        best = len / 2; best_ring.clear();
        for (int h : cyc) { int nm = G.name[G.e[h].to]; if (is_block[nm]) best_ring.push_back(key_of[nm]); }
      }
    };
    if (pinch >= 0) { ++bases; if (bfs(pinch)) extract(pinch); return; }
    std::vector<uint8_t> dead(n, 0);
    int mid = -1, x = -1;
    while (true) {                                           // median crossing; components without an odd cycle are dropped
      if (C.empty()) return;
      const Cand& c = C[C.size() / 2];
      mid = c.rank; x = c.x;
      if (bfs(x)) break;
      for (int a : q) dead[a >> 1] = 1;
      C.erase(std::remove_if(C.begin(), C.end(), [&](const Cand& k) { return dead[k.x]; }), C.end());
    }
    extract(x);
    if (C.size() == 1) return;
    // sides of the cycle: 1 = side of s*, 2 = side of u*
    std::vector<int> next(n, -1), in(n, -1);                 // cycle half-edges leaving / (reversed) entering a node
    int net = 0; std::vector<int> cr;
    for (int h : cyc) {
      int r = G.e[h].rev, a = G.e[r].to, b = G.e[h].to;
      next[a] = h; in[b] = r; net += G.e[h].sgn;
      if (G.e[h].g0 >= 0) cr.push_back(G.e[h].g0);
      if (G.e[h].g1 >= 0) cr.push_back(G.e[h].g1);
    }
    if (net != 1 && net != -1) throw Fail("planar ring: winding is not 1");
    std::sort(cr.begin(), cr.end());
    const uint8_t left = net == 1 ? 1 : 2, right = 3 - left;
    std::vector<uint8_t> side(n, 0), hs(G.e.size(), 0);
    std::vector<int> st;
    for (int h : cyc) {
      int v = G.e[h].to, o = G.off[v], d = G.off[v + 1] - o;
      uint8_t cur = left;
      for (int k = 1; k < d; ++k) {
        int g = o + (next[v] - o + k) % d;
        if (g == in[v]) { cur = right; continue; }
        hs[g] = cur;
        int t = G.e[g].to;
        if (next[t] >= 0) { if (hs[G.e[g].rev] && hs[G.e[g].rev] != cur) throw Fail("planar ring: chord on two sides"); continue; }
        if (side[t] && side[t] != cur) throw Fail("planar ring: piece on two sides");
        if (!side[t]) { side[t] = cur; st.push_back(t); }
      }
    }
    auto flood = [&] {
      while (!st.empty()) {
        int v = st.back(); st.pop_back();
        for (int h = G.off[v]; h < G.off[v + 1]; ++h) {
          int t = G.e[h].to;
          if (next[t] >= 0) continue;
          if (!side[t]) { side[t] = side[v]; st.push_back(t); }
          else if (side[t] != side[v]) throw Fail("planar ring: piece on two sides");
        }
      }
    };
    flood();
    for (const Cand& c : C) {                                // pieces that do not touch the cycle: parity along Gamma decides
      if (next[c.x] >= 0) continue;
      uint8_t want = (std::lower_bound(cr.begin(), cr.end(), c.rank) - cr.begin()) & 1 ? 2 : 1;
      if (!side[c.x]) { side[c.x] = want; st.push_back(c.x); flood(); }
      else if (side[c.x] != want) throw Fail("planar ring: side disagrees with crossings");
    }
    Graph sub[2]; std::vector<Cand> SC[2];
    for (int z = 0; z < 2; ++z) {                            // copy each closed side
      const uint8_t me = uint8_t(z + 1);
      std::vector<int> id(n, -1), he(G.e.size(), -1);
      Graph& S2 = sub[z];
      for (int v = 0; v < n; ++v) if (next[v] >= 0 || side[v] == me) {
        id[v] = S2.size(); S2.name.push_back(G.name[v]);
        S2.bd.push_back(uint8_t((G.bd[v] & me) | (next[v] >= 0 ? me ^ 3 : 0)));
      }
      S2.off.push_back(0);
      for (int v = 0; v < n; ++v) if (id[v] >= 0) {
        for (int h = G.off[v]; h < G.off[v + 1]; ++h) {
          bool keep = next[v] < 0 || h == next[v] || h == in[v] || hs[h] == me;
          if (!keep) continue;
          he[h] = int(S2.e.size()); S2.e.push_back(G.e[h]);
        }
        S2.off.push_back(int(S2.e.size()));
      }
      for (auto& e : S2.e) { e.to = id[e.to]; e.rev = he[e.rev]; if (e.to < 0 || e.rev < 0) throw Fail("planar ring: broken half-edge"); }
      for (const Cand& c : C) if ((z == 0 ? c.rank < mid : c.rank > mid) && he[c.h] >= 0) SC[z].push_back({c.rank, he[c.h], id[c.x]});
    }
    { std::vector<int>().swap(G.off); std::vector<Edge>().swap(G.e); std::vector<int>().swap(G.name); std::vector<uint8_t>().swap(G.bd); C.clear(); C.shrink_to_fit(); }
    { std::vector<int>().swap(next); std::vector<int>().swap(in); std::vector<uint8_t>().swap(side); std::vector<uint8_t>().swap(hs); }
    // The search and split arrays must go too: held by every open call, they would add up to O(M log n) (Section S10).
    { std::vector<int>().swap(q); std::vector<int>().swap(cyc); std::vector<int>().swap(cr); std::vector<int>().swap(st); std::vector<uint8_t>().swap(dead); }
    // A side whose two boundary cycles share a node needs one BFS only: finish it first, so that the parts left waiting
    // are never of this kind and together hold O(M) nodes.
    auto pinched = [&](int z) { return std::find(sub[z].bd.begin(), sub[z].bd.end(), uint8_t(3)) != sub[z].bd.end(); };
    const int first = pinched(1) ? 1 : 0;
    for (int z : {first, 1 - first}) if (!SC[z].empty()) solve(std::move(sub[z]), std::move(SC[z]), depth + 1); else sub[z] = Graph();
  }

  // low(l,i,j): is the block low? The maximal low blocks are listed top-down.
  template <class Low>
  void build_and_solve(int n, int L, int cap, Low low, const Gamma& g) {
    const int64_t N = int64_t(n) * S;
    std::vector<int32_t> lab(size_t(n) * n, -1);
    std::vector<uint64_t> todo{key(L, 0, 0)};
    while (!todo.empty()) {
      uint64_t k = todo.back(); todo.pop_back();
      int l = klev(k); uint64_t i = ki(k), j = kj(k);
      if (l <= cap && low(l, i, j)) {
        int id = int(key_of.size()); key_of.push_back(k);
        size_t s = size_t(1) << l;
        for (size_t r = i * s; r < (i + 1) * s; ++r) std::fill_n(lab.begin() + r * n + j * s, s, id);
      } else if (l > 0) for (int c = 0; c < 4; ++c) todo.push_back(key(l - 1, 2 * i + (c >> 1), 2 * j + (c & 1)));
    }
    const int M = int(key_of.size());
    is_block.assign(M, 1);
    struct Raw { int b; int64_t t; int c; Pt p; };           // block, position on its perimeter, contact, point
    std::vector<Raw> raw; std::vector<std::pair<int64_t, int>> ext;
    int nc = 0;
    auto at = [&](int64_t r, int64_t c) { return r < 0 || c < 0 || r >= n || c >= n ? -1 : lab[size_t(r) * n + c]; };
    auto perim = [](const Rect& a, Pt p) -> int64_t {         // increasing = positive rotation (x right, y down), from the NE corner
      int64_t s = a.r1 - a.r0;
      if (p.x == a.c1 && p.y < a.r1) return p.y - a.r0;
      if (p.y == a.r1 && p.x > a.c0) return s + a.c1 - p.x;
      if (p.x == a.c0 && p.y > a.r0) return 2 * s + a.r1 - p.y;
      return 3 * s + p.x - a.c0;
    };
    auto add = [&](int b, int c, Pt p) { Rect a = rect_of(key_of[b]); raw.push_back({b, perim(a, p), c, p}); };
    for (int b = 0; b < M; ++b) {
      uint64_t k = key_of[b]; int l = klev(k); int64_t s = int64_t(1) << l, r0 = int64_t(ki(k)) * s, c0 = int64_t(kj(k)) * s;
      Rect a = rect_of(k); Pt m = centre(a);
      const int nb[4] = {at(r0, c0 + s), at(r0 + s, c0), at(r0, c0 - 1), at(r0 - 1, c0)};
      const Pt sp[4] = {{m.y, a.c1}, {a.r1, m.x}, {m.y, a.c0}, {a.r0, m.x}};
      for (int d = 0; d < 4; ++d) if (nb[d] >= 0) {
        int lb = klev(key_of[nb[d]]);
        if (lb > l || (lb == l && d < 2)) { add(b, nc, sp[d]); add(nb[d], nc, sp[d]); ++nc; }
      }
      // corner contacts, created from the north-west block, or from the north-east one if only that diagonal exists
      auto corner = [&](int q, int64_t y, int64_t x) {
        if (q < 0) return false;
        Rect z = rect_of(key_of[q]);
        return (z.r0 == y * S || z.r1 == y * S) && (z.c0 == x * S || z.c1 == x * S);
      };
      auto pair_at = [&](int64_t y, int64_t x, bool main) {    // both blocks of a diagonal have the vertex as a corner
        int p = main ? at(y - 1, x - 1) : at(y - 1, x), q = main ? at(y, x) : at(y, x - 1);
        return corner(p, y, x) && corner(q, y, x);
      };
      auto emit = [&](int64_t y, int64_t x, bool A, bool Bd) {
        Pt p{y * S, x * S};
        if (A) { add(at(y - 1, x - 1), nc, p); add(at(y, x), nc, p); }
        if (Bd) { add(at(y - 1, x), nc, p); add(at(y, x - 1), nc, p); }
        ++nc;
      };
      { int64_t y = r0 + s, x = c0 + s; if (y < n && x < n && pair_at(y, x, true)) emit(y, x, true, pair_at(y, x, false)); }
      { int64_t y = r0 + s, x = c0; if (y < n && x > 0 && pair_at(y, x, false) && !pair_at(y, x, true)) emit(y, x, false, true); }
      Pt p;
      if (boundary_point(a, N, p)) { add(b, nc, p); ext.push_back({-perim({0, N, 0, N}, p), nc}); ++nc; }
    }
    std::vector<int32_t>().swap(lab);
    const int E = M + nc; const bool he = !ext.empty();
    for (int c = 0; c < nc; ++c) { key_of.push_back(0); is_block.push_back(0); }
    if (he) { key_of.push_back(EXT); is_block.push_back(1); }
    std::sort(raw.begin(), raw.end(), [](const Raw& a, const Raw& b) { return a.b != b.b ? a.b < b.b : a.t < b.t; });
    std::sort(ext.begin(), ext.end());
    Graph G; int nn = E + (he ? 1 : 0);
    G.name.resize(nn); for (int v = 0; v < nn; ++v) G.name[v] = v;
    G.bd.assign(nn, 0); G.off.assign(nn + 1, 0);
    for (auto& r : raw) { ++G.off[r.b + 1]; ++G.off[M + r.c + 1]; }
    for (auto& x : ext) { ++G.off[M + x.second + 1]; ++G.off[E + 1]; }
    for (int v = 0; v < nn; ++v) G.off[v + 1] += G.off[v];
    G.e.resize(G.off[nn]);
    // contact nodes: degree 2 except four-block corners, where the spokes go SE, SW, NW, NE (positive rotation)
    struct Cr { int64_t ip; uint64_t rem, den; int h, x; bool second; };
    std::vector<Cr> crs;
    std::vector<int> fill(G.off.begin(), G.off.end() - 1);
    auto link = [&](int h, int r, int a, int b) { G.e[h] = {b, r, 0, 0, -1, -1}; G.e[r] = {a, h, 0, 0, -1, -1}; };
    for (auto& r : raw) {
      int c = M + r.c, h = fill[r.b]++, d = G.off[c + 1] - G.off[c], slot;
      Pt m = centre(rect_of(key_of[r.b]));
      if (d == 4) slot = m.y > r.p.y ? (m.x > r.p.x ? 0 : 1) : (m.x < r.p.x ? 2 : 3); else slot = fill[c]++ - G.off[c];
      int back = G.off[c] + slot; link(h, back, r.b, c);
      int64_t base = 0; int cnt = 0, sg = 0;                  // exact crossings with Gamma: position along it as integer part + fraction
      auto hit = [&](int64_t Pa, int64_t Pb, int64_t Qa, int64_t Qb, int64_t line, int64_t from, int64_t to, bool horizontal) {
        int64_t a = Pa - line, b = Qa - line;
        if (!((a < 0 && b > 0) || (a > 0 && b < 0))) return;
        int64_t den = Qa - Pa, num = (line - Pa) * (Qb - Pb);  // crossing = Pb + num/den
        if (den < 0) { den = -den; num = -num; }
        int64_t dir = to > from ? 1 : -1, w = dir * num, off = dir * (Pb - from);   // distance from the start = off + w/den
        int64_t fl = w >= 0 ? w / den : -((-w + den - 1) / den); uint64_t rem = uint64_t(w - fl * den);
        int64_t ip = off + fl;
        if (ip < 0 || ip >= std::abs(to - from)) return;
        crs.push_back({base + ip, rem, uint64_t(den), h, r.b, cnt > 0}); ++cnt;
        sg += side_sign(m, r.p, g, horizontal);
      };
      hit(m.y, m.x, r.p.y, r.p.x, g.hy, g.hx0, g.hx1, true);
      base = std::abs(g.hx1 - g.hx0);
      hit(m.x, m.y, r.p.x, r.p.y, g.vx, g.vy0, g.vy1, false);
      if ((cnt & 1) != (crossings(m, r.p, g) & 1)) throw Fail("planar ring: crossing count differs");
      G.e[h].sgn = int8_t(sg); G.e[back].sgn = int8_t(-sg); G.e[h].par = G.e[back].par = int8_t(cnt & 1);
    }
    for (size_t z = 0; z < ext.size(); ++z) { int c = M + ext[z].second; link(G.off[E] + int(z), fill[c]++, E, c); }
    std::vector<Raw>().swap(raw);
    std::sort(crs.begin(), crs.end(), [](const Cr& a, const Cr& b) { return a.ip != b.ip ? a.ip < b.ip : a.rem * b.den < b.rem * a.den; });
    std::vector<Cand> C;
    for (size_t z = 0; z < crs.size(); ++z) {
      Edge &e = G.e[crs[z].h], &r = G.e[e.rev];
      if (e.g0 < 0) e.g0 = r.g0 = int(z); else e.g1 = r.g1 = int(z);
      C.push_back({int(z), crs[z].h, crs[z].x});
    }
    H_nodes = nn; H_edges = G.e.size() / 2;
    solve(std::move(G), std::move(C), 0);
  }
};
}  // namespace vcl
