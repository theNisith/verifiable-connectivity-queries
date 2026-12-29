// Design alternative: one Merkle quadtree per layer instead of one joint tree (plan: preregistration/design_tests_2026.md).
//
// The owner publishes m roots, one per layer. A certificate for a field reveals evidence only for the layers that the
// field uses. Both designs have the same interval bounds, so the prover finds the same corridor and witness; only the
// evidence differs. This program proves each query once, writes both certificates, and verifies both.
//
//   magic "VCLS", kind, B | positions of the raw buckets | positions of the summaries | corridor | witness |
//   for every used layer: the raw values, (min, max, D) of the summaries, the siblings (min, max, h)
//
// Node positions are stored once, because they are the same in every tree. This is the encoding that favors the
// alternative. Hashing, geometry, and search are those of vcl_native.cpp, which is included unchanged.
//
// Usage: per_layer_trees <rows> <cols> <b> <field> <pairs.txt> <flips> <layer.i16>...
//   prints a header and one JSON line per query; <flips> random bit flips are tried on every per-layer certificate.
#define main vcl_native_main
#include "vcl_native.cpp"
#undef main
#include <random>

using namespace vcl;

struct Forest {
  std::vector<Raster> R;
  std::vector<Pyramid> P;
  std::vector<Tree> T;
};

struct SplitManifest {
  int rows, cols, L, b, m;
  std::vector<Hash> roots;
};

static std::vector<uint8_t> split_certificate(const Cert& C, const Forest& X, const Field& F) {
  Writer w;
  w.bytes(reinterpret_cast<const uint8_t*>("VCLS"), 4);
  w.u8(C.kind); w.svar(C.B);
  w.var(C.raw.size());
  for (auto& r : C.raw) { w.var(ki(r.first)); w.var(kj(r.first)); }
  w.var(C.sums.size());
  for (auto& s : C.sums) w.pos(s.k);
  w.var(C.corridor.size());
  for (auto k : C.corridor) w.pos(k);
  w.var(C.ring.size());
  for (auto k : C.ring) w.pos(k);
  for (int z = 0; z < F.m; ++z) {
    if (!F.used(z)) continue;
    const Tree& T = X.T[z];
    const Pyramid& P = X.P[z];
    std::map<uint64_t, NodeVal> known;
    for (auto& r : C.raw) {
      for (int16_t v : T.bucket(ki(r.first), kj(r.first))) w.i16(v);
      known[r.first] = {P.get(T.b, ki(r.first), kj(r.first)), T.gh(T.b, ki(r.first), kj(r.first))};
    }
    for (auto& s : C.sums) {
      int l = klev(s.k);
      w.stats(P.get(l, ki(s.k), kj(s.k)), 1);
      w.bytes(T.digest(l, ki(s.k), kj(s.k)).data(), 32);
      known[s.k] = {P.get(l, ki(s.k), kj(s.k)), T.gh(l, ki(s.k), kj(s.k))};
    }
    std::vector<NodeVal> sibs;
    auth_walk(known, T.b, T.L, 1, [&](uint64_t ck) {
      sibs.push_back({P.get(klev(ck), ki(ck), kj(ck)), T.gh(klev(ck), ki(ck), kj(ck))});
      return sibs.back();
    });
    w.var(sibs.size());
    for (auto& s : sibs) { w.stats(s.st, 1); w.bytes(s.h.data(), 32); }
  }
  return w.out;
}

static Verdict split_verify(const SplitManifest& M, const Field& F, const std::vector<uint8_t>& bytes, int sr, int sc, int ur, int uc) {
  try {
    const int L = M.L, b = M.b, k = 1 << b, m = M.m;
    if (F.m != m) throw Fail("field and manifest disagree on the number of layers");
    const int64_t N = (int64_t(1) << L) * S;
    if (sr < 0 || sc < 0 || ur < 0 || uc < 0 || sr >= M.rows || ur >= M.rows || sc >= M.cols || uc >= M.cols) throw Fail("query outside raster");
    size_t used_layers = 0;
    for (int z = 0; z < m; ++z) used_layers += F.used(z);
    if (!used_layers) throw Fail("the field uses no layer");
    Reader rd(bytes);
    char magic[4];
    rd.bytes(reinterpret_cast<uint8_t*>(magic), 4);
    if (std::memcmp(magic, "VCLS", 4)) throw Fail("bad magic");
    uint8_t kind = rd.u8();
    int64_t B64 = rd.svar();
    if (kind > 2 || B64 < NEG || B64 > INT32_MAX) throw Fail("bad header");
    const int32_t B = int32_t(B64);
    std::vector<uint64_t> rawk(rd.count(2 + 2 * used_layers * k * k));
    const uint64_t side = 1ULL << (L - b);
    std::set<uint64_t> seen;
    for (auto& x : rawk) {
      uint64_t i = rd.var(), j = rd.var();
      if (i >= side || j >= side) throw Fail("bucket out of range");
      x = key(b, i, j);
      if (!seen.insert(x).second) throw Fail("duplicate bucket");
    }
    std::vector<uint64_t> sumk(rd.count(1 + 36 * used_layers));
    for (auto& x : sumk) {
      x = rd.pos(L);
      if (x == EXT || klev(x) < b) throw Fail("summary below bucket level");
      if (!seen.insert(x).second) throw Fail("duplicate summary");
    }
    if (seen.empty()) throw Fail("nothing revealed");
    std::vector<uint64_t> corridor(rd.count(1));
    for (auto& x : corridor) { x = rd.pos(L); if (x == EXT) throw Fail("exterior in corridor"); }
    std::vector<uint64_t> ring(rd.count(1));
    for (auto& x : ring) x = rd.pos(L);

    std::map<uint64_t, Stats> bounds;                                    // merged over the used layers
    std::map<uint64_t, std::vector<std::vector<int16_t>>> raw;           // bucket -> layer -> values
    for (int z = 0; z < m; ++z) {
      if (!F.used(z)) continue;
      std::map<uint64_t, NodeVal> known;
      for (uint64_t x : rawk) {
        std::vector<int16_t> v(size_t(k) * k);
        for (auto& c : v) c = rd.i16();
        Stats st;
        st.mn[0] = *std::min_element(v.begin(), v.end()); st.mx[0] = *std::max_element(v.begin(), v.end());
        known[x] = {st, node_hash(0, b, uint32_t(ki(x)), uint32_t(kj(x)), st, 1, leaf_digest(v.data(), v.size()))};
        auto& slot = raw[x];
        slot.resize(m);
        slot[z] = std::move(v);
      }
      for (uint64_t x : sumk) {
        Stats st = rd.stats(1);
        Hash D;
        rd.bytes(D.data(), 32);
        known[x] = {st, node_hash(klev(x) == b ? 0 : 1, klev(x), uint32_t(ki(x)), uint32_t(kj(x)), st, 1, D)};
      }
      uint64_t nsib = rd.count(36), used = 0;
      auth_walk(known, b, L, 1, [&](uint64_t) -> NodeVal {
        if (used >= nsib) throw Fail("too few sibling hashes");
        ++used;
        NodeVal v;
        v.st = rd.stats(1);
        rd.bytes(v.h.data(), 32);
        return v;
      });
      if (used != nsib) throw Fail("unused sibling hashes");
      auto rt = known.find(key(L, 0, 0));
      if (rt == known.end() || rt->second.h != M.roots[z]) throw Fail("root mismatch");
      for (auto& [x, v] : known) { Stats& s = bounds[x]; s.mn[z] = v.st.mn[0]; s.mx[z] = v.st.mx[0]; }
    }
    if (rd.p != bytes.size()) throw Fail("trailing bytes");

    auto stats = [&](uint64_t pk) -> Stats {
      int l = klev(pk);
      if (l >= b) {
        auto it = bounds.find(pk);
        if (it == bounds.end()) throw Fail("block not authenticated");
        return it->second;
      }
      uint64_t bi = ki(pk) >> (b - l), bj = kj(pk) >> (b - l);
      auto it = raw.find(key(b, bi, bj));
      if (it == raw.end()) throw Fail("bucket of small block not revealed");
      int s = 1 << l, r0 = int((ki(pk) << l) - (bi << b)), c0 = int((kj(pk) << l) - (bj << b));
      Stats st{};
      for (int z = 0; z < m; ++z) {
        if (!F.used(z)) continue;
        st.mn[z] = 32767; st.mx[z] = VOID;
        for (int r = r0; r < r0 + s; ++r)
          for (int c = c0; c < c0 + s; ++c) {
            int16_t v = it->second[z][size_t(r) * k + c];
            st.mn[z] = std::min(st.mn[z], v); st.mx[z] = std::max(st.mx[z], v);
          }
      }
      return st;
    };
    auto contains = [&](uint64_t pk, int r, int c) { int l = klev(pk); return (uint64_t(r) >> l) == ki(pk) && (uint64_t(c) >> l) == kj(pk); };
    if (B > NEG) {
      if (corridor.empty() || !contains(corridor.front(), sr, sc) || !contains(corridor.back(), ur, uc)) throw Fail("corridor does not join s and u");
      for (size_t q = 0; q < corridor.size(); ++q) {
        if (F.lo(stats(corridor[q])) < B) throw Fail("corridor block below B");
        Pt p; bool seg;
        if (q && (!contact(rect_of(corridor[q - 1]), rect_of(corridor[q]), p, seg) || !seg)) throw Fail("corridor blocks not edge-adjacent");
      }
    } else if (!corridor.empty()) {
      throw Fail("corridor given for an unreachable pair");
    }
    if (kind == 2) {
      if (F.hi(stats(key(L, 0, 0))) > B) throw Fail("no-witness claim but values above B exist");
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

// SHA-256 compressions that the joint verifier computes (inputs have fixed lengths; padding takes at least 9 bytes).
static size_t compressions(const Cert& C, int b, int L, int m) {
  auto blocks = [](size_t len) { return (len + 9 + 63) / 64; };
  const size_t node = blocks(3 + 8 + 4 * size_t(m) + 32), leaf = blocks(1 + 2 * size_t(m) * (size_t(1) << (2 * b))), inner = blocks(129);
  std::set<uint64_t> level_nodes, all;
  for (auto& r : C.raw) all.insert(r.first);
  for (auto& s : C.sums) all.insert(s.k);
  size_t total = C.raw.size() * (leaf + node) + C.sums.size() * node;
  for (int l = b; l < L; ++l) {
    std::set<uint64_t> parents;
    for (uint64_t x : all) if (klev(x) == l) parents.insert(key(l + 1, ki(x) / 2, kj(x) / 2));
    total += parents.size() * (inner + node);
    all.insert(parents.begin(), parents.end());
  }
  return total;
}

int main(int argc, char** argv) {
  try {
    if (argc < 8) throw Fail("per_layer_trees <rows> <cols> <b> <field> <pairs.txt> <flips> <layer.i16>...");
    int rows = atoi(argv[1]), cols = atoi(argv[2]), b = atoi(argv[3]), flips = atoi(argv[6]);
    std::vector<std::string> paths(argv + 7, argv + argc);
    Raster R = load_raster(paths, rows, cols);
    auto t0 = std::chrono::steady_clock::now();
    Pyramid P = build_pyramid(R);
    Tree T = build_tree(R, P, b);
    double joint_ms = ms_since(t0);
    b = T.b;
    Field F = parse_field(argv[4], R.m);
    Forest X;
    for (auto& p : paths) X.R.push_back(load_raster({p}, rows, cols));
    t0 = std::chrono::steady_clock::now();
    for (auto& r : X.R) X.P.push_back(build_pyramid(r));
    for (int z = 0; z < R.m; ++z) X.T.push_back(build_tree(X.R[z], X.P[z], b));
    double split_ms = ms_since(t0);
    Manifest M{rows, cols, R.L, b, R.m, T.root()};
    SplitManifest W{rows, cols, R.L, b, R.m, {}};
    for (auto& t : X.T) W.roots.push_back(t.root());
    size_t nodes = 0;
    for (auto& lv : T.h) nodes += lv.size();
    size_t used = 0;
    for (int z = 0; z < R.m; ++z) used += F.used(z);
    printf("{\"header\":true,\"m\":%d,\"used\":%zu,\"b\":%d,\"root\":\"%s\",\"raster_bytes\":%zu,\"joint_hash_bytes\":%zu,\"split_hash_bytes\":%zu,"
           "\"joint_owner_ms\":%.1f,\"split_owner_ms\":%.1f}\n", R.m, used, b, hex(M.root).c_str(), size_t(rows) * cols * 2 * R.m,
           nodes * (32 + 4 * size_t(R.m)), nodes * 36 * size_t(R.m), joint_ms, split_ms);
    std::mt19937_64 rng(20261228);
    std::ifstream pf(argv[5]);
    int sr, sc, ur, uc;
    while (pf >> sr >> sc >> ur >> uc) {
      Prover pr{R, P, T, F, R.L};
      Cert C = pr.prove(sr, sc, ur, uc);
      auto joint = serialise(C, T.k, T.m);
      auto split = split_certificate(C, X, F);
      auto t1 = std::chrono::steady_clock::now();
      Verdict v = verify(M, F, joint, sr, sc, ur, uc);
      double tj = ms_since(t1);
      t1 = std::chrono::steady_clock::now();
      Verdict y = split_verify(W, F, split, sr, sc, ur, uc);
      double ts = ms_since(t1);
      int rejected = 0, same = 0, wrong = 0;
      for (int q = 0; q < flips; ++q) {
        auto bad = split;
        size_t bit = rng() % (bad.size() * 8);
        bad[bit / 8] ^= uint8_t(1u << (bit % 8));
        Verdict z = split_verify(W, F, bad, sr, sc, ur, uc);
        if (!z.ok) ++rejected; else if (z.B == C.B) ++same; else ++wrong;
      }
      printf("{\"s\":[%d,%d],\"u\":[%d,%d],\"B\":%d,\"kind\":%d,\"corridor\":%zu,\"ring\":%zu,\"raw\":%zu,\"sums\":%zu,\"joint\":%zu,\"split\":%zu,"
             "\"joint_verify_ms\":%.4f,\"split_verify_ms\":%.4f,\"joint_ok\":%s,\"split_ok\":%s,\"compressions\":%zu,\"flips\":[%d,%d,%d]}\n",
             sr, sc, ur, uc, C.B, C.kind, C.corridor.size(), C.ring.size(), C.raw.size(), C.sums.size(), joint.size(), split.size(), tj, ts,
             v.ok && v.B == C.B ? "true" : "false", y.ok && y.B == C.B ? "true" : "false", compressions(C, b, R.L, R.m), rejected, same, wrong);
      fflush(stdout);
    }
    return 0;
  } catch (const std::exception& e) {
    fprintf(stderr, "error: %s\n", e.what());
    return 2;
  }
}
