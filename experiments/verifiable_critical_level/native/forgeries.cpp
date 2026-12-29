// Deliberate forgeries against the verifier of vcl_native.cpp, which is included unchanged.
//
// The attacker is a server that holds the owner's tree. It can reveal any block with its true values and hashes, and it can
// also change every byte of a certificate. Each case is one lie, built so that only the check aimed at it can stop it. The
// case counts as stopped only if the verifier rejects it for one of the expected reasons.
//
// Usage: forgeries <trials> <seed>
//   Random rasters of 6 to 40 cells a side (padded to a power of two), two layers, voids, smooth or rough, four fields, b = 1
//   to 3. Prints one line per kind of forgery (kind, tried, accepted, stopped by another check) and exits with 1 if a false
//   statement was accepted, an expected check did not fire, or a kind was tried fewer than 20 times.
#define main vcl_native_main
#include "vcl_native.cpp"
#undef main
#include <functional>
#include <random>

using namespace vcl;

struct Row { long tried = 0, accepted = 0, other = 0; };
static std::map<std::string, Row> table;
static long controls = 0, wrong = 0;

// A certificate that reveals exactly what the claim (kind, B, corridor, ring) needs, with honest values and hashes.
static Cert assemble(const Prover& pr, int kind, int32_t B, std::vector<uint64_t> corridor, std::vector<uint64_t> ring) {
  const Tree& T = pr.T;
  const Pyramid& P = pr.P;
  Cert C;
  C.kind = uint8_t(kind); C.B = B; C.corridor = std::move(corridor); C.ring = std::move(ring);
  std::set<uint64_t> rawset, sumset;
  auto need = [&](uint64_t k) {
    if (k == EXT) return;
    int l = klev(k);
    if (l < T.b) rawset.insert(key(T.b, ki(k) >> (T.b - l), kj(k) >> (T.b - l)));
    else sumset.insert(k);
  };
  for (auto k : C.corridor) need(k);
  for (auto k : C.ring) need(k);
  if (C.kind == 2 || (rawset.empty() && sumset.empty())) sumset.insert(key(T.L, 0, 0));
  for (auto k : rawset) sumset.erase(k);
  std::map<uint64_t, NodeVal> known;
  for (auto k : rawset) {
    C.raw.push_back({k, T.bucket(ki(k), kj(k))});
    known[k] = {P.get(T.b, ki(k), kj(k)), T.gh(T.b, ki(k), kj(k))};
  }
  for (auto k : sumset) {
    C.sums.push_back({k, P.get(klev(k), ki(k), kj(k)), T.digest(klev(k), ki(k), kj(k))});
    known[k] = {P.get(klev(k), ki(k), kj(k)), T.gh(klev(k), ki(k), kj(k))};
  }
  auth_walk(known, T.b, T.L, T.m, [&](uint64_t k) {
    NodeVal v{P.get(klev(k), ki(k), kj(k)), T.gh(klev(k), ki(k), kj(k))};
    C.sibs.push_back(v);
    return v;
  });
  return C;
}

int main(int argc, char** argv) try {
  if (argc != 3) throw Fail("forgeries <trials> <seed>");
  const int trials = atoi(argv[1]);
  std::mt19937 rng(static_cast<unsigned>(atoi(argv[2])));
  auto below = [&](size_t n) { return size_t(rng() % n); };
  const char* specs[] = {"1,-1", "1,0", "-1,2", "1,-1;5"};

  for (int t = 0; t < trials; ++t) {
    int rows = 6 + int(below(35)), cols = 6 + int(below(35)), b = 1 + int(below(3)), rough = 1 + int(below(3));
    double void_share = below(3) ? 0.0 : 0.12;
    auto raster = [&]() {
      Raster R;
      R.rows = rows; R.cols = cols; R.m = 2;
      while (R.n < std::max(rows, cols)) { R.n <<= 1; ++R.L; }
      double a = 2 + below(6), c = 2 + below(6), d = double(below(100));
      for (int k = 0; k < 2; ++k) {
        std::vector<int16_t> v(size_t(R.n) * R.n, VOID);
        for (int r = 0; r < rows; ++r)
          for (int q = 0; q < cols; ++q)
            v[size_t(r) * R.n + q] = int16_t(k ? int(below(4)) : int(40 * std::sin(r / a + d) * std::cos(q / c)) + int(below(size_t(1 + 12 * (rough - 1) + 3))));
        R.v.push_back(std::move(v));
      }
      if (void_share > 0)
        for (int r = 0; r < rows; ++r)
          for (int q = 0; q < cols; ++q)
            if (rng() % 1000 < void_share * 1000) R.v[0][size_t(r) * R.n + q] = R.v[1][size_t(r) * R.n + q] = VOID;
      return R;
    };
    Raster R = raster(), R2 = raster();
    if (b > R.L) b = R.L;
    Pyramid P = build_pyramid(R), P2 = build_pyramid(R2);
    Tree T = build_tree(R, P, b), T2 = build_tree(R2, P2, b);
    Manifest M{rows, cols, R.L, b, 2, T.root()}, M2{rows, cols, R.L, b, 2, T2.root()};
    size_t which = below(4);
    Field F = parse_field(specs[which], 2), F2 = parse_field(specs[(which + 1) % 4], 2);

    for (int z = 0; z < 6; ++z) {
      int sr = int(below(size_t(rows))), sc = int(below(size_t(cols))), ur = int(below(size_t(rows))), uc = int(below(size_t(cols)));
      if (sr == ur && sc == uc) continue;
      Prover pr{R, P, T, F, below(2) ? R.L : b};
      Cert C = pr.prove(sr, sc, ur, uc);
      const int32_t B = C.B;
      auto check = [&](const Manifest& m, const Field& f, const Cert& c, int a0, int a1, int a2, int a3) {
        return verify(m, f, serialise(c, T.k, T.m), a0, a1, a2, a3);
      };
      Verdict v0 = check(M, F, C, sr, sc, ur, uc);
      if (!v0.ok || v0.B != B) throw Fail("control: an honest certificate was rejected: " + v0.why);
      if (serialise(assemble(pr, C.kind, C.B, C.corridor, C.ring), T.k, T.m) != serialise(C, T.k, T.m)) throw Fail("control: assemble differs from prove");
      ++controls;

      // one forged statement: accepted is a break unless the statement is true
      auto lie = [&](const std::string& name, const Verdict& v, int32_t truth, std::initializer_list<const char*> reasons) {
        Row& r = table[name];
        ++r.tried;
        if (v.ok) { ++r.accepted; if (v.B != truth) { ++wrong; printf("FALSE STATEMENT ACCEPTED: %s, claimed %d, true %d\n", name.c_str(), v.B, truth); } return; }
        for (const char* e : reasons) if (v.why == e) return;
        ++r.other;
        if (r.other <= 3) printf("  %s stopped by: %s\n", name.c_str(), v.why.c_str());
      };
      auto here = [&](const std::string& name, const Cert& c, std::initializer_list<const char*> reasons) { lie(name, check(M, F, c, sr, sc, ur, uc), B, reasons); };
      auto level_of = [&](uint64_t k) { return F.lo(P.get(klev(k), ki(k), kj(k))); };
      auto top_of = [&](uint64_t k) { return F.hi(P.get(klev(k), ki(k), kj(k))); };

      // ------------------------------------------------ claims above the truth
      if (B > NEG) {
        const int32_t up = B + 1 + int32_t(below(5));
        here("level too high, honest evidence", assemble(pr, C.kind, up, C.corridor, C.ring), {"corridor block below B"});
        // leave out the cells that are too low, so that every shown block is high
        std::vector<uint64_t> gap;
        {
          Prover q{R, P, T, F, 0};
          q.B = B;
          for (uint64_t k : q.corridor(sr, sc, ur, uc)) if (level_of(k) >= B + 1) gap.push_back(k);
        }
        uint64_t s0 = key(0, uint64_t(sr), uint64_t(sc)), u0 = key(0, uint64_t(ur), uint64_t(uc));
        if (gap.size() >= 2 && gap.front() == s0 && gap.back() == u0)
          here("level too high, low cells of the path left out", assemble(pr, C.kind, B + 1, gap, C.ring), {"corridor blocks not edge-adjacent"});
        // stop at the last high cell before the gap
        if (level_of(s0) >= B + 1) here("level too high, path stops before the gap", assemble(pr, C.kind, B + 1, {s0}, C.ring), {"corridor does not join s and u"});
        // a path of high cells that may also step diagonally
        {
          std::map<uint64_t, uint64_t> prev;
          std::vector<uint64_t> q;
          if (level_of(s0) >= B + 1) { q.push_back(s0); prev[s0] = s0; }
          for (size_t h = 0; h < q.size(); ++h)
            for (int dr = -1; dr <= 1; ++dr)
              for (int dc = -1; dc <= 1; ++dc) {
                int64_t r = int64_t(ki(q[h])) + dr, c = int64_t(kj(q[h])) + dc;
                if (r < 0 || c < 0 || r >= R.n || c >= R.n) continue;
                uint64_t y = key(0, uint64_t(r), uint64_t(c));
                if (level_of(y) >= B + 1 && !prev.count(y)) { prev[y] = q[h]; q.push_back(y); }
              }
          if (prev.count(u0)) {
            std::vector<uint64_t> path{u0};
            while (path.back() != s0) path.push_back(prev[path.back()]);
            std::reverse(path.begin(), path.end());
            here("level too high, path with diagonal steps", assemble(pr, C.kind, B + 1, path, C.ring), {"corridor blocks not edge-adjacent"});
          }
        }
        // raise the values of the low blocks, keep all hashes
        {
          Cert c = assemble(pr, C.kind, up, C.corridor, C.ring);
          for (auto& s : c.sums) if (F.lo(s.st) < up && F.lo(s.st) > NEG) for (int k = 0; k < 2; ++k) s.st.mn[k] = s.st.mx[k];
          for (auto& r : c.raw) for (auto& x : r.second) if (x != VOID) x = int16_t(x + 200 * F.w[&x - r.second.data() < T.k * T.k ? 0 : 1]);
          here("level too high, values raised", c, {"root mismatch", "revealed node inconsistent with its children"});
        }
        // two places that are joined at no level (or a void on the way): a corridor over the void
      } else {
        std::vector<uint64_t> walk;
        int r = sr, q = sc;
        walk.push_back(key(0, uint64_t(r), uint64_t(q)));
        while (q != uc) { q += uc > q ? 1 : -1; walk.push_back(key(0, uint64_t(r), uint64_t(q))); }
        while (r != ur) { r += ur > r ? 1 : -1; walk.push_back(key(0, uint64_t(r), uint64_t(q))); }
        here("joined at no level, corridor across voids", assemble(pr, C.kind, -1000, walk, C.ring), {"corridor block below B"});
      }

      // ------------------------------------------------ claims below the truth ("separated" although joined)
      const int32_t low = B > NEG ? B - 1 - int32_t(below(4)) : NEG;
      if (B > NEG) {
        here("level too low, honest evidence", assemble(pr, C.kind, low, C.corridor, C.ring),
             {"ring block active above B", "endpoint block active above B", "no-witness claim but values above B exist"});
        here("level too low, 'nothing is above B'", assemble(pr, 2, low, C.corridor, {}), {"no-witness claim but values above B exist"});
        here("level too low, cell of s as witness", assemble(pr, 1, low, C.corridor, {key(0, uint64_t(sr), uint64_t(sc))}), {"endpoint block active above B"});
        // search all closed walks of low blocks, with the exterior: an odd one would be a valid forgery
        Prover q{R, P, T, F, pr.cap};
        q.B = low;
        bool found = true;
        try { here("level too low, any odd ring of low blocks", assemble(pr, 0, low, C.corridor, q.ring(sr, sc, ur, uc)), {}); } catch (const Fail&) { found = false; }
        if (!found) ++table["level too low, any odd ring of low blocks"].tried;
      }
      // every low cell or block of the grid at the claimed level
      std::vector<uint64_t> lows;
      for (int l = 0; l <= R.L; ++l)
        for (uint64_t i = 0; i < (uint64_t(R.n) >> l); ++i)
          for (uint64_t j = 0; j < (uint64_t(R.n) >> l); ++j) if (top_of(key(l, i, j)) <= low) lows.push_back(key(l, i, j));
      int64_t N = int64_t(R.n) * S;
      auto inner = [&](uint64_t k) { Pt p; return !boundary_point(rect_of(k), N, p); };
      if (B > NEG && !lows.empty()) {
        uint64_t x = lows[below(lows.size())];
        auto has = [&](uint64_t k, int r, int c) { return (uint64_t(r) >> klev(k)) == ki(k) && (uint64_t(c) >> klev(k)) == kj(k); };
        if (!has(x, sr, sc) && !has(x, ur, uc))
          here("level too low, another cold block as witness", assemble(pr, 1, low, C.corridor, {x}), {"endpoint block contains neither endpoint"});
        // a real closed walk of low blocks somewhere on the map
        std::vector<uint64_t> walk{x};
        for (int step = 0; step < 12; ++step) {
          std::vector<uint64_t> next;
          for (uint64_t y : lows) { Pt p; bool seg; if (y != walk.back() && contact(rect_of(walk.back()), rect_of(y), p, seg)) next.push_back(y); }
          if (next.empty()) break;
          walk.push_back(next[below(next.size())]);
        }
        if (walk.size() >= 2) {
          std::vector<uint64_t> loop = walk;
          for (size_t i = walk.size() - 1; i-- > 1;) loop.push_back(walk[i]);
          here("level too low, a closed walk that separates nothing", assemble(pr, 0, low, C.corridor, loop), {"ring does not separate s and u", "ring step invalid or degenerate"});
        }
        if (inner(x)) here("level too low, outside entered from an inner block", assemble(pr, 0, low, C.corridor, {x, EXT}), {"ring step invalid or degenerate"});
        here("level too low, ring of the outside only", assemble(pr, 0, low, C.corridor, {EXT, EXT}), {"ring step invalid or degenerate"});
        here("level too low, ring of one block", assemble(pr, 0, low, C.corridor, {x}), {"ring too short"});
      }
      // damage a true ring, also under a true level: an incomplete proof must not pass
      if (C.kind == 0) {
        Gamma g(sr, sc, ur, uc);
        for (int e = 0; e < 3; ++e) {
          std::vector<uint64_t> ring = C.ring;
          size_t d = below(ring.size());
          ring.erase(ring.begin() + long(d));
          if (ring.size() < 2) continue;
          size_t m = ring.size();
          if (step_parity(ring[(d + m - 1) % m], ring[d % m], g, N) < 0)
            here("ring with one block missing", assemble(pr, 0, B, C.corridor, ring), {"ring step invalid or degenerate"});
        }
        if (B > NEG) {
          std::vector<uint64_t> cold;
          for (uint64_t k : C.ring) if (k == EXT || top_of(k) <= low) cold.push_back(k);
          if (cold.size() >= 2 && cold.size() < C.ring.size())
            here("level too low, warm blocks of the ring left out", assemble(pr, 0, low, C.corridor, cold), {"ring step invalid or degenerate", "ring does not separate s and u"});
        }
        // the ring of a joined pair: lower the shown maxima of a ring at a too low level
        if (B > NEG) {
          Cert c = assemble(pr, 0, low, C.corridor, C.ring);
          for (auto& s : c.sums) if (F.hi(s.st) > low) for (int k = 0; k < 2; ++k) s.st.mx[k] = s.st.mn[k];
          for (auto& r : c.raw) for (auto& v : r.second) if (v != VOID) v = int16_t(v - 200 * F.w[&v - r.second.data() < T.k * T.k ? 0 : 1]);
          here("level too low, values lowered", c, {"root mismatch", "revealed node inconsistent with its children"});
        }
      }

      // ------------------------------------------------ true certificates in the wrong place
      lie("certificate of another map under this root", check(M2, F, C, sr, sc, ur, uc), INT32_MAX, {"root mismatch"});
      {
        Prover p2{R2, P2, T2, F, pr.cap};
        Cert c2 = p2.prove(sr, sc, ur, uc);
        if (c2.B != B) lie("answer of another map under this root", check(M, F, c2, sr, sc, ur, uc), B, {"root mismatch"});
      }
      {
        Prover pf{R, P, T, F2, pr.cap};
        int32_t b2 = pf.widest(sr, sc, ur, uc);
        if (b2 != B) lie("certificate of one field for another", check(M, F2, C, sr, sc, ur, uc), b2,
                         {"corridor block below B", "ring block active above B", "endpoint block active above B", "no-witness claim but values above B exist", "corridor given for an unreachable pair"});
      }
      {
        int r = int(below(size_t(rows))), c = int(below(size_t(cols)));
        int32_t b2 = pr.widest(r, c, ur, uc);
        pr.B = B;
        if (b2 != B) lie("certificate of one pair for another", check(M, F, C, r, c, ur, uc), b2,
                         {"corridor does not join s and u", "endpoint block contains neither endpoint", "ring does not separate s and u", "ring step invalid or degenerate"});
      }
      lie("place outside the map", check(M, F, C, rows, sc, ur, uc), INT32_MAX, {"query outside raster"});
      // move a shown block to another place, or swap its two layers
      if (!C.sums.empty()) {
        Cert c = C;
        auto& s = c.sums[below(c.sums.size())];
        uint64_t side = 1ULL << (R.L - klev(s.k));
        if (side > 1) {
          uint64_t old = s.k;
          s.k = key(klev(old), ki(old) ^ 1, kj(old));
          here("shown block moved to another place", c, {"root mismatch", "duplicate summary", "revealed node inconsistent with its children", "too few sibling hashes", "unused sibling hashes", "block not authenticated"});
          s.k = old;
        }
        std::swap(s.st.mn[0], s.st.mn[1]); std::swap(s.st.mx[0], s.st.mx[1]);
        if (std::memcmp(&s.st.mn, &s.st.mx, 4) && (s.st.mn[0] != s.st.mn[1] || s.st.mx[0] != s.st.mx[1]))
          here("the two layers of a block swapped", c, {"root mismatch", "revealed node inconsistent with its children"});
      }
      // point to a block that the certificate does not show
      if (B > NEG && !C.sibs.empty()) {
        Cert c = C;
        uint64_t hidden = key(0, uint64_t(ur), uint64_t(uc));
        std::set<uint64_t> shown;
        for (auto& r : c.raw) shown.insert(r.first);
        if (!shown.count(key(b, uint64_t(ur) >> b, uint64_t(uc) >> b))) {
          c.corridor.push_back(hidden);
          here("block that is not shown", c, {"bucket of small block not revealed"});
        }
        c = C;
        c.sibs.push_back(c.sibs.back());
        here("unused hash added", c, {"unused sibling hashes"});
        c = C;
        c.sibs.pop_back();
        here("hash left out", c, {"too few sibling hashes"});
        c = C;
        NodeVal& s = c.sibs[below(c.sibs.size())];
        for (int k = 0; k < 2; ++k) { s.st.mx[k] = 32767; }
        here("bounds of a hidden block changed", c, {"root mismatch", "revealed node inconsistent with its children"});
      }
    }
  }

  long tried = 0, accepted = 0, other = 0;
  bool enough = true;
  for (auto& [name, r] : table) {
    printf("%-58s tried %6ld  accepted %ld  other check %ld\n", name.c_str(), r.tried, r.accepted, r.other);
    tried += r.tried; accepted += r.accepted; other += r.other;
    enough = enough && r.tried >= 20;
  }
  printf("{\"honest\":%ld,\"kinds\":%zu,\"forgeries\":%ld,\"accepted\":%ld,\"false_accepted\":%ld,\"other_check\":%ld}\n", controls, table.size(), tried, accepted, wrong, other);
  return wrong || other || !enough;
} catch (const Fail& e) {
  fprintf(stderr, "error: %s\n", e.what());
  return 2;
}
