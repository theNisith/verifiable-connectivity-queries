// Compares the planar ring search (ring_planar.h, Corollary 2) with the two earlier searches of vcl_native.cpp, which is
// included unchanged. Every command prints JSON lines and exits with 1 if two searches disagree on the number of blocks, a ring
// fails the verifier's step and parity checks, or a certificate is refused.
//
//   ring_search random <seed> <rings>          random and structured grids of 3 to 64 cells a side; every eighth query also builds
//                                              and verifies a certificate with the option to hand over
//   ring_search hard <checker|winding|nested> <n> <default|path|handover|planar>          grids on which the earlier searches are slow
//   ring_search real <rows> <cols> <field> <pairs.txt> <parts> <part> <layer.i16>...     all three searches on real layers
#define main vcl_native_main
#include "vcl_native.cpp"
#undef main
#include <cmath>
#include <random>
using namespace vcl;

static void set_env(const char* k, const char* v) {
#ifdef _WIN32
  _putenv_s(k, v);
#else
  setenv(k, v, 1);
#endif
}
static Raster raster(int n, const std::vector<std::vector<int16_t>>& layers) {
  Raster R;
  R.rows = R.cols = n; R.m = int(layers.size());
  while (R.n < n) { R.n <<= 1; ++R.L; }
  for (auto& x : layers) {
    R.v.emplace_back(size_t(R.n) * R.n, VOID);
    for (int r = 0; r < n; ++r) std::copy_n(x.begin() + size_t(r) * n, n, R.v.back().begin() + size_t(r) * R.n);
  }
  return R;
}
static Prover prover(const Raster& R, const Pyramid& P, const Tree& T, const Field& F, int cap, const char* roots, const char* budget) {
  set_env("VCL_RING_ROOTS", roots); set_env("VCL_RING_BUDGET", budget);
  return Prover{R, P, T, F, cap};
}
static bool needs_ring(const Prover& p, int sr, int sc, int ur, int uc) {
  int32_t a = p.cell(sr, sc), b = p.cell(ur, uc);
  return a != NEG && b != NEG && a != p.B && b != p.B && !(p.B > NEG && p.F.hi(p.P.get(p.R.L, 0, 0)) <= p.B);
}
static bool valid(const std::vector<uint64_t>& w, const Prover& p, int sr, int sc, int ur, int uc) {
  Gamma g(sr, sc, ur, uc);
  int parity = 0;
  for (size_t i = 0; i < w.size(); ++i) {
    if (w[i] != EXT && p.F.hi(p.P.get(klev(w[i]), ki(w[i]), kj(w[i]))) > p.B) return false;
    int s = step_parity(w[i], w[(i + 1) % w.size()], g, int64_t(p.R.n) * S);
    if (s < 0) return false;
    parity ^= s;
  }
  return w.size() >= 2 && parity;
}

static int random_grids(int seed, long want) {
  std::mt19937 r(seed);
  long rings = 0, grids = 0, exterior = 0, split = 0, certs = 0, handed = 0;
  int depth = 0;
  size_t longest = 0;
  double level_ratio = 0;
  while (rings < want) {
    ++grids;
    int n = 3 + int(r() % (r() % 4 == 0 ? 62 : 22)), m = 1 + int(r() % 2), kind = int(r() % 6), lv = 2 + int(r() % (r() % 2 ? 4 : 40));
    int voids = r() % 3 ? 0 : int(r() % 40);
    double phase = double(r() % 7);
    std::vector<std::vector<int16_t>> L(m, std::vector<int16_t>(size_t(n) * n));
    for (int k = 0; k < m; ++k)
      for (int i = 0; i < n * n; ++i) {
        int y = i / n, x = i % n, f;
        if (kind == 0) f = int(r() % lv);                                                        // noise
        else if (kind == 1) f = int(lv * (1 + std::sin(y * 0.5 + k) * std::cos(x * 0.4 + phase)));    // smooth
        else if (kind == 2) f = ((x + y) & 1) ? int(r() % lv) : lv + int(r() % lv);                // checkerboard
        else if (kind == 3) f = (y % 2 == 0 || ((y / 2) % 2 ? x == 0 : x == n - 1)) ? lv + int(r() % 2) : int(r() % 2);  // serpentine
        else if (kind == 4) f = std::max(std::abs(y - n / 2), std::abs(x - n / 2)) % 4 < 2 ? lv + int(r() % 2) : int(r() % 3);  // nested frames
        else f = ((y / 4 + x / 4) & 1) ? int(r() % 2) + lv / 2 : int(r() % lv);                    // patches
        L[k][i] = int(r() % 100) < voids ? VOID : int16_t(f);
      }
    Raster R = raster(n, L);
    Pyramid P = build_pyramid(R);
    Tree T = build_tree(R, P, 1);
    Field F = parse_field(m == 1 ? (r() % 4 ? "1" : "-1") : (r() % 2 ? "1,-1" : "2,1"), m);
    int cap = r() % 3 == 0 ? 0 : (r() % 2 ? R.L : 1 + int(r() % 2));
    for (int q = 0; q < 30 && rings < want; ++q) {
      int sr = int(r() % n), sc = int(r() % n), ur = int(r() % n), uc = int(r() % n);
      if (sr == ur && sc == uc) continue;
      Prover p = prover(R, P, T, F, cap, "", "-1");
      p.B = p.widest(sr, sc, ur, uc);
      if (!needs_ring(p, sr, sc, ur, uc)) continue;
      PlanarRing o;
      auto a = p.ring(sr, sc, ur, uc), b = p.ring_planar(sr, sc, ur, uc, &o);
      ++rings;
      size_t widest_level = *std::max_element(o.level_nodes.begin(), o.level_nodes.end());
      if (a.size() != b.size() || !valid(a, p, sr, sc, ur, uc) || !valid(b, p, sr, sc, ur, uc) || widest_level > 4 * o.H_nodes) {
        printf("{\"error\":\"seed %d grid %ld n %d kind %d cap %d: %zu and %zu blocks\"}\n", seed, grids, n, kind, cap, a.size(), b.size());
        return 1;
      }
      split += o.regions > 1; depth = std::max(depth, o.max_depth); longest = std::max(longest, a.size());
      level_ratio = std::max(level_ratio, double(widest_level) / double(o.H_nodes));
      exterior += std::count(b.begin(), b.end(), EXT) > 0;
      if (rings % 8 == 0) {
        static const char* budgets[] = {"0", "0.5", "2"};
        const char* roots = r() % 2 ? "path" : "";
        Prover h = prover(R, P, T, F, cap, roots, budgets[r() % 3]);
        Cert C = h.prove(sr, sc, ur, uc);
        Verdict v = verify(Manifest{n, n, R.L, T.b, m, T.root()}, F, serialise(C, T.k, T.m), sr, sc, ur, uc);
        ++certs; handed += h.switched;
        if (!v.ok || v.B != p.B || C.kind != 0 || C.ring.size() != a.size()) { printf("{\"error\":\"certificate: %s\"}\n", v.why.c_str()); return 1; }
      }
    }
  }
  printf("{\"seed\":%d,\"grids\":%ld,\"rings\":%ld,\"through_exterior\":%ld,\"split\":%ld,\"max_depth\":%d,\"longest\":%zu,"
         "\"max_level_over_nodes\":%.2f,\"certificates\":%ld,\"handed_over\":%ld}\n",
         seed, grids, rings, exterior, split, depth, longest, level_ratio, certs, handed);
  return 0;
}

static int hard_grid(const std::string& family, int n, const std::string& mode) {
  std::vector<int16_t> x(size_t(n) * n);
  auto at = [&](int r, int c) -> int16_t& { return x[size_t(r) * n + c]; };
  int sr = n / 2, sc = n / 8 | 1, ur = n / 2, uc = n - n / 8;
  if (family == "checker") {     // single high cells on a checkerboard of low ones, and tall high walls through s and u
    for (int r = 0; r < n; ++r) for (int c = 0; c < n; ++c) at(r, c) = ((r + c) & 1) ? 9 : 5;
    for (int r = n / 8; r < n - n / 8; ++r) at(r, sc) = at(r, uc) = 9;
  } else if (family == "winding") {  // two high rows joined only by a serpentine, every other cell of which has level B
    for (int r = 0; r < n; ++r) for (int c = 0; c < n; ++c) at(r, c) = (r & 1) ? 1 : ((c & 1) ? 9 : 5);
    for (int r = 1; r < n - 1; r += 2) at(r, (r / 2) % 2 ? 1 : n - 1) = 9;
    for (int c = 0; c < n; ++c) at(0, c) = at(n - 2, c) = 9;
    sr = 0; sc = n / 2; ur = n - 2; uc = n / 2;
  } else if (family == "nested") {   // closed low frames around s and a large low square inside them: one part stays large at every depth
    sr = sc = ur = n / 2; uc = n - 2;
    for (int r = 0; r < n; ++r) for (int c = 0; c < n; ++c) {
      int y = r - n / 2, z = c - n / 2, d = std::max(std::abs(y), std::abs(z));
      bool low = (d >= n / 4 && d <= n / 2 - 4 && (d - n / 4) % 4 == 0) || (std::min(y, z) >= 3 && std::max(y, z) <= n / 4 - 4) || (z == 4 && y >= 0 && y <= 3);
      at(r, c) = low ? 5 : 9;
    }
  } else throw Fail("unknown family");
  Raster R = raster(n, {x});
  Pyramid P = build_pyramid(R);
  Tree T = build_tree(R, P, 3);
  Field F = parse_field("1", 1);
  Prover p = prover(R, P, T, F, R.L, mode == "path" || mode == "handover" ? "path" : "", mode == "handover" ? "1" : mode == "planar" ? "0" : "-1");
  p.B = p.widest(sr, sc, ur, uc);
  auto t = std::chrono::steady_clock::now();
  auto w = p.ring(sr, sc, ur, uc);
  double ms = ms_since(t);
  bool ok = valid(w, p, sr, sc, ur, uc);
  printf("{\"family\":\"%s\",\"n\":%d,\"search\":\"%s\",\"B\":%d,\"ring\":%zu,\"ring_ms\":%.1f,\"handed_over\":%s,\"ok\":%s}\n",
         family.c_str(), n, mode.c_str(), p.B, w.size(), ms, p.switched ? "true" : "false", ok ? "true" : "false");
  return ok ? 0 : 1;
}

static int real_map(int argc, char** argv) {
  int rows = atoi(argv[2]), cols = atoi(argv[3]), parts = atoi(argv[6]), part = atoi(argv[7]), k = 0, bad = 0;
  Raster R = load_raster(std::vector<std::string>(argv + 8, argv + argc), rows, cols);
  Pyramid P = build_pyramid(R);
  Tree T = build_tree(R, P, 3);
  Field F = parse_field(argv[4], R.m);
  Prover a = prover(R, P, T, F, R.L, "", "-1"), b = prover(R, P, T, F, R.L, "path", "-1");
  std::ifstream pf(argv[5]);
  for (int sr, sc, ur, uc; pf >> sr >> sc >> ur >> uc; ++k) {
    if (k % parts != part) continue;
    a.B = b.B = b.widest(sr, sc, ur, uc);
    if (!needs_ring(a, sr, sc, ur, uc)) { printf("{\"pair\":%d,\"needs_ring\":false}\n", k); continue; }
    std::vector<uint64_t> w[3];
    double ms[3];
    for (int z = 0; z < 3; ++z) {
      auto t = std::chrono::steady_clock::now();
      w[z] = z == 0 ? a.ring(sr, sc, ur, uc) : z == 1 ? b.ring(sr, sc, ur, uc) : a.ring_planar(sr, sc, ur, uc);
      ms[z] = ms_since(t);
    }
    bool ok = w[0].size() == w[2].size() && w[1].size() == w[2].size() && valid(w[2], a, sr, sc, ur, uc);
    bad += !ok;
    printf("{\"pair\":%d,\"needs_ring\":true,\"ring\":[%zu,%zu,%zu],\"ok\":%s,\"ring_ms\":[%.1f,%.1f,%.1f],\"path_scans_per_cell\":%.3f}\n",
           k, w[0].size(), w[1].size(), w[2].size(), ok ? "true" : "false", ms[0], ms[1], ms[2], b.scans / R.n / R.n);
  }
  return bad ? 1 : 0;
}

int main(int argc, char** argv) {
  try {
    std::string cmd = argc > 1 ? argv[1] : "";
    if (cmd == "random" && argc == 4) return random_grids(atoi(argv[2]), atol(argv[3]));
    if (cmd == "hard" && argc == 5) return hard_grid(argv[2], atoi(argv[3]), argv[4]);
    if (cmd == "real" && argc > 8) return real_map(argc, argv);
    throw Fail("usage: see header of ring_search.cpp");
  } catch (const std::exception& e) {
    fprintf(stderr, "%s\n", e.what());
    return 2;
  }
}
