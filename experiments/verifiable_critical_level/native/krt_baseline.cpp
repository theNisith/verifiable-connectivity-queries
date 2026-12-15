// Baseline: owner-precomputed connectivity ordering (Kruskal reconstruction tree, KRT).
//
// The owner sorts the 4-neighbour edges of one field f by min(f(a), f(b)), runs Kruskal for a maximum
// spanning forest, and records the merge tree. Listing leaves (cells) in DFS order, the critical level of
// (s, u) is the minimum of the "gap" array M over the leaf positions between s and u. The owner commits:
//   POS: cell index -> leaf position (Merkle tree over buckets of 2^q entries, uint32 each)
//   M:   gap levels in leaf order (Merkle min-segment tree over buckets of 2^q int32 entries)
// A proof reveals the two POS buckets with their authentication paths and the canonical cover of the
// M range (raw buckets at both ends, (min, digest) summaries inside) with its authentication paths.
// The M tree is an aggregate Merkle tree: a node's digest is H(min_l || h_l || min_r || h_r), so every
// revealed minimum is bound to the root. Proofs are serialized (fixed-width little-endian fields: 4-byte
// bucket or node positions, 4-byte entries and minima, 32-byte hashes) and checked by verify_proof(), which
// sees only the two roots, q, the grid width and the query cells. The serialized length equals the byte
// count of the revealed node sets (proof_bytes), which the program asserts for every proof.
// With KRT_DUMP=<dir> every proof is also written to <dir>/<k>.bin for the independent Python checker.
//
// Usage: krt_baseline <rows> <cols> <q> <pairs.txt> <field.i16>
// Prints a JSON header (build time, storage, roots) and one JSON line per pair (B, proof bytes, verified).
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <map>
#include <set>
#include <stdexcept>
#include <string>
#include <vector>

#include "sha256.h"

using vcl::Hash;
using vcl::Sha256;
constexpr int16_t VOID = -32768;
constexpr int32_t NEG = INT32_MIN;

static double ms_since(std::chrono::steady_clock::time_point t) {
  return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t).count();
}

static void put32(std::vector<uint8_t>& o, uint32_t v) { for (int i = 0; i < 4; ++i) o.push_back(uint8_t(v >> (8 * i))); }
static Hash agg(int32_t ml, const Hash& hl, int32_t mr, const Hash& hr) {
  Sha256 s;
  s.update(&ml, 4); s.update(hl.data(), 32); s.update(&mr, 4); s.update(hr.data(), 32);
  return s.digest();
}

struct MerkleArray {  // binary Merkle tree over buckets of 2^q fixed-size entries; with_min: aggregate (min) tree
  int q = 3, depth = 0;
  size_t nb = 0;
  bool with_min = false;
  std::vector<std::vector<Hash>> h;  // h[0] = buckets
  std::vector<std::vector<int32_t>> mn;  // node minima (with_min only)
  template <class LeafFn>
  void build(size_t entries, int q_, LeafFn leaf) {
    q = q_;
    nb = (entries + (size_t(1) << q) - 1) >> q;
    size_t w = 1;
    depth = 0;
    while (w < nb) { w <<= 1; ++depth; }
    h.assign(depth + 1, {});
    h[0].resize(w);
    if (with_min) { mn.assign(depth + 1, {}); mn[0].resize(w); }
    for (size_t b = 0; b < w; ++b) h[0][b] = leaf(b, with_min ? &mn[0][b] : nullptr);
    for (int l = 1; l <= depth; ++l) {
      h[l].resize(h[l - 1].size() / 2);
      if (with_min) mn[l].resize(h[l].size());
      for (size_t i = 0; i < h[l].size(); ++i) {
        if (with_min) {
          mn[l][i] = std::min(mn[l - 1][2 * i], mn[l - 1][2 * i + 1]);
          h[l][i] = agg(mn[l - 1][2 * i], h[l - 1][2 * i], mn[l - 1][2 * i + 1], h[l - 1][2 * i + 1]);
        } else {
          Sha256 s;
          s.update(h[l - 1][2 * i].data(), 32);
          s.update(h[l - 1][2 * i + 1].data(), 32);
          h[l][i] = s.digest();
        }
      }
    }
  }
  // Serialize the siblings needed to recompute the root from the known nodes, in canonical order
  // (level ascending, parent ascending, left child first): 32-byte hash, then the 4-byte min if with_min.
  void put_siblings(std::vector<uint8_t>& o, std::set<std::pair<int, size_t>> known) const {
    for (int l = 0; l < depth; ++l) {
      std::set<size_t> parents;
      for (auto& [lv, i] : known) if (lv == l) parents.insert(i / 2);
      for (size_t p : parents) {
        for (size_t c = 2 * p; c < 2 * p + 2; ++c)
          if (!known.count({l, c})) {
            o.insert(o.end(), h[l][c].begin(), h[l][c].end());
            if (with_min) put32(o, uint32_t(mn[l][c]));
          }
        known.insert({l + 1, p});
      }
    }
  }
  size_t nodes() const { size_t t = 0; for (auto& v : h) t += v.size(); return t; }
  // bytes of an authentication set: revealed buckets (raw), revealed summaries (min + digest), siblings (hash + min)
  size_t proof_bytes(const std::set<std::pair<int, size_t>>& raw, const std::set<std::pair<int, size_t>>& summ,
                     size_t entry_bytes, size_t min_bytes) const {
    std::set<std::pair<int, size_t>> known(raw.begin(), raw.end());
    known.insert(summ.begin(), summ.end());
    size_t sib = 0;
    for (int l = 0; l < depth; ++l) {
      std::set<size_t> parents;
      for (auto& [lv, i] : known) if (lv == l) parents.insert(i / 2);
      for (size_t p : parents) {
        for (size_t c = 2 * p; c < 2 * p + 2; ++c) if (!known.count({l, c})) ++sib;
        known.insert({l + 1, p});
      }
    }
    return raw.size() * ((size_t(1) << q) * entry_bytes + 4) + summ.size() * (min_bytes + 32 + 4) + sib * (32 + min_bytes);
  }
};

static std::string hexs(const Hash& h) {
  static const char* d = "0123456789abcdef";
  std::string s;
  for (auto c : h) { s += d[c >> 4]; s += d[c & 15]; }
  return s;
}

// Verifier: sees only the proof bytes, the two roots and depths, q, the grid width and the query cells.
// It recomputes both roots and returns the range minimum of the gaps between the two leaf positions.
// (Queries with a void endpoint or s == u are answered from the field itself and are not proven here.)
static bool verify_proof(const std::vector<uint8_t>& o, const Hash& proot, const Hash& mroot, int pdepth, int mdepth, int q,
                         int cols, int sr, int sc, int ur, int uc, int32_t& B) {
  size_t at = 0;
  auto get32 = [&]() -> uint32_t {
    if (at + 4 > o.size()) throw std::runtime_error("short proof");
    uint32_t v = 0; for (int i = 0; i < 4; ++i) v |= uint32_t(o[at + i]) << (8 * i); at += 4; return v;
  };
  auto gethash = [&]() { if (at + 32 > o.size()) throw std::runtime_error("short proof"); Hash h; std::memcpy(h.data(), &o[at], 32); at += 32; return h; };
  try {
    size_t bsz = size_t(1) << q, s = size_t(sr) * cols + sc, u = size_t(ur) * cols + uc;
    // POS
    std::map<std::pair<int, size_t>, Hash> ph;
    std::map<size_t, uint32_t> posv;
    for (size_t bk : std::set<size_t>{s >> q, u >> q}) {
      if (get32() != bk) return false;
      Sha256 hs;
      for (size_t i = 0; i < bsz; ++i) { uint32_t v = get32(); hs.update(&v, 4); posv[bk * bsz + i] = v; }
      ph[{0, bk}] = hs.digest();
    }
    for (int l = 0; l < pdepth; ++l) {
      std::set<size_t> parents;
      for (auto& [k, h] : ph) if (k.first == l) parents.insert(k.second / 2);
      for (size_t p : parents) {
        Hash c[2];
        for (int z = 0; z < 2; ++z) { auto it = ph.find({l, 2 * p + z}); c[z] = it != ph.end() ? it->second : gethash(); }
        Sha256 hs; hs.update(c[0].data(), 32); hs.update(c[1].data(), 32);
        ph[{l + 1, p}] = hs.digest();
      }
    }
    if (ph[{pdepth, 0}] != proot) return false;
    size_t a = std::min(posv[s], posv[u]), b = std::max(posv[s], posv[u]);
    if (a == b) return false;
    // M: raw end buckets, canonical cover, siblings
    size_t lb = a >> q, rb = (b - 1) >> q;
    std::map<std::pair<int, size_t>, std::pair<int32_t, Hash>> mh;
    int32_t best = INT32_MAX;
    for (size_t bk : std::set<size_t>{lb, rb}) {
      if (get32() != bk) return false;
      Sha256 hs; int32_t m = INT32_MAX;
      for (size_t i = 0; i < bsz; ++i) {
        int32_t v = int32_t(get32()); hs.update(&v, 4); m = std::min(m, v);
        size_t gi = bk * bsz + i;
        if (gi >= a && gi < b) best = std::min(best, v);
      }
      mh[{0, bk}] = {m, hs.digest()};
    }
    size_t lo = lb + 1, hi = rb;
    int lev = 0;
    std::set<std::pair<int, size_t>> cover;
    while (lo < hi) { if (lo & 1) cover.insert({lev, lo++}); if (hi & 1) cover.insert({lev, --hi}); lo >>= 1; hi >>= 1; ++lev; }
    for (auto& [lv, i] : cover) {
      if (get32() != ((uint32_t(lv) << 27) | uint32_t(i))) return false;
      int32_t m = int32_t(get32()); Hash h = gethash();
      mh[{lv, i}] = {m, h}; best = std::min(best, m);
    }
    for (int l = 0; l < mdepth; ++l) {
      std::set<size_t> parents;
      for (auto& [k, v] : mh) if (k.first == l) parents.insert(k.second / 2);
      for (size_t p : parents) {
        std::pair<int32_t, Hash> c[2];
        for (int z = 0; z < 2; ++z) {
          auto it = mh.find({l, 2 * p + z});
          if (it != mh.end()) c[z] = it->second; else { Hash h = gethash(); int32_t m = int32_t(get32()); c[z] = {m, h}; }
        }
        mh[{l + 1, p}] = {std::min(c[0].first, c[1].first), agg(c[0].first, c[0].second, c[1].first, c[1].second)};
      }
    }
    if (mh[{mdepth, 0}].second != mroot) return false;
    if (at != o.size()) return false;
    B = best;
    return true;
  } catch (const std::exception&) {
    return false;
  }
}

int main(int argc, char** argv) {
  try {
    if (argc != 6) throw std::runtime_error("krt_baseline <rows> <cols> <q> <pairs.txt> <field.i16>");
    int rows = atoi(argv[1]), cols = atoi(argv[2]), q = atoi(argv[3]);
    size_t V = size_t(rows) * cols;
    std::vector<int16_t> f(V);
    std::ifstream in(argv[5], std::ios::binary);
    in.read(reinterpret_cast<char*>(f.data()), std::streamsize(V * 2));
    if (!in) throw std::runtime_error("short field file");

    auto t0 = std::chrono::steady_clock::now();
    // edges bucketed by weight (counting sort, descending)
    std::vector<uint32_t> cnt(65537, 0);
    auto wkey = [](int16_t w) { return size_t(32767 - int(w)); };  // descending order
    auto for_edges = [&](auto fn) {
      for (int r = 0; r < rows; ++r)
        for (int c = 0; c < cols; ++c) {
          size_t a = size_t(r) * cols + c;
          if (f[a] == VOID) continue;
          if (c + 1 < cols && f[a + 1] != VOID) fn(a, a + 1, std::min(f[a], f[a + 1]));
          if (r + 1 < rows && f[a + cols] != VOID) fn(a, a + cols, std::min(f[a], f[a + cols]));
        }
    };
    for_edges([&](size_t, size_t, int16_t w) { ++cnt[wkey(w) + 1]; });
    for (size_t i = 1; i < cnt.size(); ++i) cnt[i] += cnt[i - 1];
    size_t E = cnt.back();
    std::vector<uint32_t> ea(E), eb(E);
    std::vector<int16_t> ew(E);
    {
      std::vector<uint32_t> fill(cnt.begin(), cnt.end() - 1);
      for_edges([&](size_t a, size_t b, int16_t w) { size_t p = fill[wkey(w)]++; ea[p] = uint32_t(a); eb[p] = uint32_t(b); ew[p] = w; });
    }
    // Kruskal reconstruction tree: leaves 0..V-1, internal nodes V.. ; parent links and children
    std::vector<uint32_t> uf(V), comp_node(V);
    for (size_t i = 0; i < V; ++i) { uf[i] = uint32_t(i); comp_node[i] = uint32_t(i); }
    auto find = [&](uint32_t x) { while (uf[x] != x) { uf[x] = uf[uf[x]]; x = uf[x]; } return x; };
    std::vector<uint32_t> left, right;
    std::vector<int32_t> level;
    for (size_t e = 0; e < E; ++e) {
      uint32_t a = find(ea[e]), b = find(eb[e]);
      if (a == b) continue;
      uint32_t node = uint32_t(V + left.size());
      left.push_back(comp_node[a]); right.push_back(comp_node[b]); level.push_back(ew[e]);
      uf[a] = b; comp_node[b] = node;
    }
    // join remaining components (and void cells) under NEG-level virtual nodes
    std::vector<uint32_t> roots;
    for (size_t i = 0; i < V; ++i) if (find(uint32_t(i)) == i) roots.push_back(comp_node[i]);
    while (roots.size() > 1) {
      std::vector<uint32_t> next;
      for (size_t i = 0; i + 1 < roots.size(); i += 2) {
        uint32_t node = uint32_t(V + left.size());
        left.push_back(roots[i]); right.push_back(roots[i + 1]); level.push_back(NEG);
        next.push_back(node);
      }
      if (roots.size() % 2) next.push_back(roots.back());
      roots.swap(next);
    }
    uint32_t root = roots[0];
    // DFS: leaf order and gap array (each internal node owns the gap between its two subtrees)
    std::vector<uint32_t> pos(V);
    std::vector<int32_t> M(V > 0 ? V - 1 : 0, NEG);
    std::vector<std::pair<uint32_t, int>> st{{root, 0}};
    uint32_t next_pos = 0;
    while (!st.empty()) {
      auto& [x, state] = st.back();
      if (x < V) { pos[x] = next_pos++; st.pop_back(); continue; }
      size_t k = x - V;
      if (state == 0) { state = 1; st.push_back({left[k], 0}); }
      else if (state == 1) { state = 2; M[next_pos - 1] = level[k]; st.push_back({right[k], 0}); }
      else st.pop_back();
    }
    double t_tree = ms_since(t0);
    // commitments
    auto t1 = std::chrono::steady_clock::now();
    MerkleArray PT, MT;
    size_t bsz = size_t(1) << q;
    MT.with_min = true;
    PT.build(V, q, [&](size_t b, int32_t*) {
      Sha256 s;
      for (size_t i = b * bsz; i < (b + 1) * bsz; ++i) { uint32_t v = i < V ? pos[i] : 0; s.update(&v, 4); }
      return s.digest();
    });
    MT.build(M.size(), q, [&](size_t b, int32_t* leaf_min) {
      Sha256 s;
      int32_t m = INT32_MAX;
      for (size_t i = b * bsz; i < (b + 1) * bsz; ++i) { int32_t v = i < M.size() ? M[i] : INT32_MAX; s.update(&v, 4); m = std::min(m, v); }
      *leaf_min = m;
      return s.digest();
    });
    double t_hash = ms_since(t1);
    size_t storage = V * 4 + M.size() * 4 + (PT.nodes() + MT.nodes()) * 32 + MT.nodes() * 4;
    printf("{\"header\":true,\"rows\":%d,\"cols\":%d,\"q\":%d,\"cells\":%zu,\"edges\":%zu,\"tree_ms\":%.1f,\"hash_ms\":%.1f,"
           "\"storage_bytes\":%zu,\"raster_bytes\":%zu,\"pos_root\":\"%s\",\"m_root\":\"%s\",\"pos_depth\":%d,\"m_depth\":%d}\n",
           rows, cols, q, V, E, t_tree, t_hash, storage, V * 2, hexs(PT.h[PT.depth][0]).c_str(), hexs(MT.h[MT.depth][0]).c_str(), PT.depth, MT.depth);
    const char* dump = std::getenv("KRT_DUMP");
    size_t qn = 0;

    std::ifstream pf(argv[4]);
    int sr, sc, ur, uc;
    while (pf >> sr >> sc >> ur >> uc) {
      size_t s = size_t(sr) * cols + sc, u = size_t(ur) * cols + uc;
      int32_t B;
      size_t a = std::min(pos[s], pos[u]), b = std::max(pos[s], pos[u]);
      if (f[s] == VOID || f[u] == VOID) B = NEG;
      else if (a == b) B = f[s];
      else { B = INT32_MAX; for (size_t i = a; i < b; ++i) B = std::min(B, M[i]); }
      // POS proof: the two buckets
      std::set<std::pair<int, size_t>> praw{{0, s >> q}, {0, u >> q}}, none;
      size_t pbytes = PT.proof_bytes(praw, none, 4, 0);
      // M proof: canonical cover of [a, b) at bucket granularity: raw end buckets, summaries inside
      size_t mbytes = 0;
      if (a < b) {
        size_t lb = a >> q, rb = (b - 1) >> q;
        std::set<std::pair<int, size_t>> mraw{{0, lb}, {0, rb}}, msum;
        size_t lo = lb + 1, hi = rb;  // half-open bucket range strictly inside
        int l = 0;
        while (lo < hi) {
          if (lo & 1) msum.insert({l, lo++});
          if (hi & 1) msum.insert({l, --hi});
          lo >>= 1; hi >>= 1; ++l;
        }
        mbytes = MT.proof_bytes(mraw, msum, 4, 4);
      }
      // serialize: POS buckets (index, entries), POS siblings, then M raw buckets, M summaries, M siblings
      std::vector<uint8_t> o;
      for (auto& [l, bk] : praw) { put32(o, uint32_t(bk)); for (size_t i = bk * bsz; i < (bk + 1) * bsz; ++i) put32(o, i < V ? pos[i] : 0); }
      PT.put_siblings(o, praw);
      if (a < b) {
        size_t lb = a >> q, rb = (b - 1) >> q;
        std::set<std::pair<int, size_t>> mraw{{0, lb}, {0, rb}}, msum, known;
        size_t lo = lb + 1, hi = rb;
        int l = 0;
        while (lo < hi) {
          if (lo & 1) msum.insert({l, lo++});
          if (hi & 1) msum.insert({l, --hi});
          lo >>= 1; hi >>= 1; ++l;
        }
        for (auto& [lv, bk] : mraw) { put32(o, uint32_t(bk)); for (size_t i = bk * bsz; i < (bk + 1) * bsz; ++i) put32(o, uint32_t(i < M.size() ? M[i] : INT32_MAX)); }
        for (auto& [lv, i] : msum) { put32(o, (uint32_t(lv) << 27) | uint32_t(i)); put32(o, uint32_t(MT.mn[lv][i])); o.insert(o.end(), MT.h[lv][i].begin(), MT.h[lv][i].end()); }
        known = mraw; known.insert(msum.begin(), msum.end());
        MT.put_siblings(o, known);
      }
      if (o.size() != pbytes + mbytes) throw std::runtime_error("serialized length differs from counted bytes");
      int32_t vb;
      auto tv0 = std::chrono::steady_clock::now();
      bool ok = verify_proof(o, PT.h[PT.depth][0], MT.h[MT.depth][0], PT.depth, MT.depth, q, cols, sr, sc, ur, uc, vb);
      double tv = ms_since(tv0);
      if (dump && f[s] != VOID && f[u] != VOID && s != u) {
        std::string fn = std::string(dump) + "/" + std::to_string(qn) + ".bin";
        FILE* df = fopen(fn.c_str(), "wb"); fwrite(o.data(), 1, o.size(), df); fclose(df);
      }
      ++qn;
      printf("{\"s\":[%d,%d],\"u\":[%d,%d],\"B\":%d,\"bytes\":%zu,\"pos_bytes\":%zu,\"m_bytes\":%zu,\"serialized\":%zu,\"verified\":%s,\"verify_ms\":%.4f}\n",
             sr, sc, ur, uc, B, pbytes + mbytes, pbytes, mbytes, o.size(), (ok && vb == B) ? "true" : "false", tv);
    }
    return 0;
  } catch (const std::exception& e) {
    fprintf(stderr, "error: %s\n", e.what());
    return 2;
  }
}
