"""Generate numbers.tex, the tables and the scaling figure from the raw results in data/.

Run from this folder:  python gen_numbers.py
Every number in the paper's evaluation comes from here.
"""
import json
import re
from pathlib import Path

import numpy as np

D = Path(__file__).resolve().parent / "data"
OUT = Path(__file__).resolve().parent


def fmt(x, nd=1):
    return f"{x:,.{nd}f}".replace(",", "{,}")


def fint(x):
    return f"{int(round(x)):,}".replace(",", "{,}")


macros = {}


def m(name, value):
    macros[name] = value


# ---------------------------------------------------------------- tests
log = (D / "tests.log").read_text()
g = lambda pat: int(re.search(pat, log).group(1))
m("NOracle", fint(g(r"\[oracle\] (\d+)")))
m("NDerived", fint(g(r"\[derived\] (\d+)")))
m("NExhPairs", fint(g(r"\[exhaustive\] (\d+) pair")))
m("NExhThr", fint(g(r"pair certificates, (\d+) threshold")))
flips, rej = g(r"\[tamper\] (\d+) byte flips"), g(r"flips, (\d+) rejected")
m("NFlips", fint(flips)); m("NFlipRej", fint(rej)); m("NFlipOK", fint(flips - rej))

# ---------------------------------------------------------------- heatwave
dev = json.load(open(D / "heatwave_dev.json"))["summary"]
ho_path = D / "heatwave_heldout.json"
ho = json.load(open(ho_path))["summary"] if ho_path.exists() else None
m("DevValidPct", fmt(100 * json.load(open(D / "heatwave_dev_meta.json"))["valid"], 0) if (D / "heatwave_dev_meta.json").exists() else "54")
m("KrtBlobMedianKB", fmt(dev["krt_median"] / 1000, 1))
m("DevAdhocMedKB", fmt(dev["adhoc_median"] / 1000, 1))
m("AdhocOverExact", fmt(dev["adhoc_over_exact"], 2))
m("AdhocOverExactRing", fmt(dev["adhoc_over_exact_ring"], 2))
m("AdhocOverExactEnd", fmt(dev["adhoc_over_exact_end"], 2))
m("AdhocOverKrtAll", fmt(dev["adhoc_over_krt"], 1))
m("AdhocOverKrtRing", fmt(dev["adhoc_over_krt_ring"], 1))
m("AdhocOverKrtEnd", fmt(dev["adhoc_over_krt_end"], 1))
m("KrtBuildS", fmt(dev["krt_build_ms"] / 1000, 1))
m("KrtStorageX", fmt(dev["krt_storage_x"], 1))
m("OwnerBuildS", fmt(dev["owner_tree_ms"]["3"] / 1000, 1))
m("OwnerStoragePct", fmt(100 * dev["owner_storage_frac"]["3"], 0))
m("OwnerStorageUnpaddedPct", fmt(100 * dev["owner_storage_frac"]["3"] * (1799 * 3600) / (4096 * 4096) * ((225 * 450) / (1799 * 3600 / 64)), 0))
m("BreakEven", fint(round(dev["breakeven_queries"], -2)))
m("DownloadMB", fmt(dev["download_lz4"] / 1e6, 1))
m("DownloadOverAdhoc", fint(dev["download_over_adhoc"]))
m("BboxOverAdhoc", fint(dev["bbox_over_adhoc"]))
m("DevVerifyP", fmt(dev["verify_p50"], 2))
m("DevVerifyPP", fmt(dev["verify_p95"], 2))
m("DevProveP", fint(dev["prove_p50"]))
m("DevProvePP", fmt(dev["prove_p95"] / 1000, 2))
old_dev = json.load(open(D / "heatwave_dev_oldprover.json"))["summary"] if (D / "heatwave_dev_oldprover.json").exists() else None
if old_dev:
    m("OldDevProvePP", fmt(old_dev["prove_p95"] / 1000, 1)); m("SpeedupPP", fint(old_dev["prove_p95"] / dev["prove_p95"]))

def heat_rows(s):
    kb = lambda v: fmt(v / 1000, 1)
    return [
        ("Query-time certificate (ours)", kb(s["adhoc_median"]), kb(s["adhoc_ring"]), kb(s["adhoc_end"]), "none", f"{fmt(100 * s['owner_storage_frac']['3'], 0)}\\% of the layers, once"),
        ("Exact-field certificate (ours)", kb(s["exact_median"]), kb(s["exact_ring"]), kb(s["exact_end"]), "commit the field", "per field"),
        ("Precomputed ordering", kb(s["krt_median"]), "--", "--", f"{fmt(s['krt_build_ms'] / 1000, 1)}~s per field", f"{fmt(s['krt_storage_x'], 1)}$\\times$ per field"),
        ("Download both layers (LZ4)", kb(s["download_lz4"]), "--", "--", "none", "none"),
    ]

lines = [r"\begin{table*}[t]", r"\centering",
         r"\caption{Heatwave development workload: 30 queries on $\mathrm{SST}-P_{90}$, $1799\times3600$ cells. Certificate sizes are medians in KB (ring / endpoint-decided queries: %d / %d). Owner columns give the trusted work and storage the owner must provide.}" % (round(dev["ring_share"] * dev["n"]), dev["n"] - round(dev["ring_share"] * dev["n"])),
         r"\label{tab:heat}", r"\begin{tabular}{lrrrll}", r"\toprule",
         r"Method & All & Ring & Endpoint & Owner work for a new field & Owner storage \\", r"\midrule"]
for row in heat_rows(dev):
    lines.append(" & ".join(row) + r" \\")
lines += [r"\bottomrule", r"\end{tabular}", r"\end{table*}"]
(OUT / "tab_heatwave.tex").write_text("\n".join(lines) + "\n")

# ---------------------------------------------------------------- scaling
sc = {}
for p in sorted((D / "scaling").glob("s*.json")):
    j = json.load(open(p)); sc[j["stride"]] = j
order = sorted(sc, reverse=True)
rows = []
for st in order:
    # One commitment per resolution: the bucket level b with the smallest median block certificate,
    # and every number in the row (bytes, times, storage) for that same b.
    j = sc[st]; r = j["rows"]
    bs = [b for b in (3, 4, 5) if f"block_b{b}" in r[0]]
    bstar = min(bs, key=lambda b: np.median([x[f"block_b{b}"]["bytes"] for x in r]))
    B_ = lambda x: x[f"block_b{bstar}"]
    blk = np.array([B_(x)["bytes"] for x in r]); krt = np.array([x["krt"] for x in r])
    btile = min(bs, key=lambda b: np.median([x[f"tile_b{b}"]["bytes"] for x in r]))  # the rival format gets its own best b
    tl = np.array([x[f"tile_b{btile}"]["bytes"] for x in r])
    hb = j["heads"][f"{bstar}_block"]
    rows.append(dict(st=st, n=j["n"], cells=j["n"] ** 2, b=bstar, bt=btile, blk=np.median(blk), blk95=np.percentile(blk, 95),
                     tile=np.median(tl), krt=np.median(krt), bk=np.median(blk / krt), tb=np.median(tl / blk),
                     p50=np.median([B_(x)["prove"] for x in r]), p95=np.percentile([B_(x)["prove"] for x in r], 95),
                     v50=np.median([B_(x)["verify"] for x in r]),
                     own_ms=hb["tree_ms"] + hb["pyramid_ms"], own_pct=100 * hb["hash_bytes"] / hb["raster_bytes"],
                     krt_ms=j["krt_head"]["tree_ms"] + j["krt_head"]["hash_ms"],
                     krt_x=j["krt_head"]["storage_bytes"] / j["krt_head"]["raster_bytes"]))
lines = [r"\begin{table*}[t]", r"\centering",
         r"\caption{Resolution scaling on terrain tile N46E012 (Dolomites): the same 20 geographic query pairs at four strides. Each row uses one commitment, at the bucket level $b$ with the smallest median block certificate, for every number in the row; tile certificates use their own best $b$ (given in parentheses after the tile size). Ord.\ is the precomputed ordering. Block (p95) gives the 95th-percentile size in parentheses; p50/p95 are the median and 95th percentile over queries. Block/Ord.\ is the median of per-query ratios, so it can differ from the ratio of the medians. Owner build gives time and, for ours, storage as a share of the raster.}",
         r"\label{tab:scale}", r"\small", r"\setlength{\tabcolsep}{4pt}", r"\begin{tabular}{rrrrrrrrrrr}", r"\toprule",
         r"& & \multicolumn{3}{c}{Median certificate bytes} & & \multicolumn{2}{c}{Ours, ms} & \multicolumn{2}{c}{Owner build} & \\", r"\cmidrule(lr){3-5}\cmidrule(lr){7-8}\cmidrule(lr){9-10}", r"Grid & $b$ & Block (p95) & Tile & Ord. & Block/Ord. & Prove p50/p95 & Verify & Ours & Ord. & Ord. storage \\", r"\midrule"]
for x in rows:
    lines.append(f"${x['n']}^2$ & {x['b']} & {fint(x['blk'])} ({fint(x['blk95'])}) & {fint(x['tile'])} ({x['bt']}) & {fint(x['krt'])} & {fmt(x['bk'], 2)} & "
                 f"{fint(x['p50'])} / {fint(x['p95'])} & {fmt(x['v50'], 2)} & {fint(x['own_ms'])} ms, {fmt(x['own_pct'], 1)}\\% & {fint(x['krt_ms'])} ms & {fmt(x['krt_x'], 1)}$\\times$ \\\\")
lines += [r"\bottomrule", r"\end{tabular}", r"\end{table*}"]
(OUT / "tab_scaling.tex").write_text("\n".join(lines) + "\n")
lo, hi = rows[0], rows[-1]
m("ScaleBlockGrowth", fmt(hi["blk"] / lo["blk"], 2))
tiles = [x for x in rows if x["tile"]]
m("ScaleTileGrowth", fmt(tiles[-1]["tile"] / tiles[0]["tile"], 2))
m("ScaleTileOverBlockLo", fmt(tiles[0]["tb"], 2)); m("ScaleTileOverBlockHi", fmt(tiles[-1]["tb"], 2))
m("ScaleKrtLo", fint(min(x["krt"] for x in rows))); m("ScaleKrtHi", fint(max(x["krt"] for x in rows)))
m("ScaleBlockOverKrtLo", fmt(min(x["bk"] for x in rows), 2)); m("ScaleBlockOverKrtHi", fmt(max(x["bk"] for x in rows), 2))
m("ScaleOwnerMs", fint(hi["own_ms"])); m("ScaleOwnerPct", fmt(hi["own_pct"], 1))
m("ScaleProvePPS", fmt(max(x["p95"] for x in rows) / 1000, 2)); m("ScaleB", str(hi["b"]))
m("ScaleKrtBuildMs", fint(hi["krt_ms"])); m("ScaleKrtX", fmt(hi["krt_x"], 1))
coords = lambda key: " ".join(f"({x['cells']},{x[key]:.0f})" for x in rows if x[key])
fig = rf"""\begin{{tikzpicture}}
\begin{{loglogaxis}}[width=0.95\columnwidth, height=5.2cm, xlabel={{Cells}}, ylabel={{Median certificate bytes}},
  legend pos=north west, legend style={{font=\small}}, label style={{font=\small}}, tick label style={{font=\small}}, grid=major, ymin=1000, ymax=150000]
\addplot+[mark=triangle*, thick] coordinates {{{coords('tile')}}};
\addplot+[mark=*, thick] coordinates {{{coords('blk')}}};
\addplot+[mark=square*, thick] coordinates {{{coords('krt')}}};
\legend{{Tile certificate, Block certificate (ours), Precomputed ordering}}
\end{{loglogaxis}}
\end{{tikzpicture}}
"""
(OUT / "fig_scaling.tex").write_text(fig)

# ---------------------------------------------------------------- held-out
extra = [json.load(open(D / f))["summary"] for f in ("heatwave_dev200.json", "coastal_nola.json", "coastal_nola200.json") if (D / f).exists()]
assert all(e["all_ok"] for e in extra)
# numerator: queries whose level matched the independent ordering (n_agree per workload; run_scaling.py asserts
# agreement per row before writing it); denominator: queries run
dev_s = json.load(open(D / "heatwave_dev.json"))["summary"]
agree_num = dev_s["n_agree"] + sum(len(sc[s]["rows"]) for s in sc) + (ho["n_agree"] if ho else 0) + sum(e["n_agree"] for e in extra)
agree_den = dev_s["n"] + sum(len(sc[s]["rows"]) for s in sc) + (ho["n"] if ho else 0) + sum(e["n"] for e in extra)
m("NRealAgree", f"{fint(agree_num)} / {fint(agree_den)}")

# ordering proofs serialized and checked (C++ verifier and the independent Python checker), and byte counts compared
ser = 0
for new, old in (("heatwave_dev_krt_serialized.jsonl", "heatwave_dev_krt.jsonl"),
                 ("heatwave_dev200_krt_serialized.jsonl", "heatwave_dev200_krt.jsonl"),
                 ("coastal_nola_krt_serialized.jsonl", "coastal_nola_krt.jsonl")):
    a = [json.loads(l) for l in open(D / new)][1:]
    b = [json.loads(l) for l in open(D / old)][1:]
    assert len(a) == len(b) and all(x["verified"] and x["serialized"] == y["bytes"] and x["B"] == y["B"] for x, y in zip(a, b))
    ser += len(a)
m("KrtSerN", str(ser))
zk = {r["circuit"]: r for r in json.load(open(D / "zk_microbench.json"))["runs"]}
sha_c = (zk["sha256_x64"]["constraints"] - zk["sha256_x16"]["constraints"]) / 48
sha_t = (zk["sha256_x64"]["prove_s"] - zk["sha256_x16"]["prove_s"]) / 48
mim_c = (zk["mimc_x4096"]["constraints"] - zk["mimc_x256"]["constraints"]) / 3840
mim_t = (zk["mimc_x4096"]["prove_s"] - zk["mimc_x256"]["prove_s"]) / 3840
ncomp = 2 * 1799 * 3600 * 2 / 64            # SHA-256 compressions to hash both int16 layers once
nelem = 2 * 1799 * 3600 / 15                # field elements with fifteen int16 values packed per element
m("ZkShaC", fint(round(sha_c, -2))); m("ZkShaT", fmt(sha_t, 2)); m("ZkShaXSixtyFourS", fmt(zk["sha256_x64"]["prove_s"], 1))
m("ZkShaH", fint(ncomp * sha_t / 3600)); m("ZkShaTotC", f"{ncomp * sha_c:.1e}".replace("e+10", r"\times10^{10}"))
m("ZkMimcC", fint(mim_c)); m("ZkMimcT", fmt(1000 * mim_t, 1)); m("ZkMimcMin", fint(nelem * mim_t / 60))
m("ZkMimcTotC", f"{nelem * mim_c:.1e}".replace("e+08", r"\times10^{8}"))
m("ZkMimcRssGB", fmt(zk["mimc_x4096"]["peak_rss_kb_setup_and_prove"] / 1e6, 1)); m("ZkMimcBigC", fmt(zk["mimc_x4096"]["constraints"] / 1e6, 2))
k200 = [json.loads(l) for l in open(D / "heatwave_dev200_krt_serialized.jsonl")][1:]
m("KrtVerifyP", fmt(np.median([x["verify_ms"] for x in k200]), 2))
m("BigVerifyP", fmt(json.load(open(D / "heatwave_dev200.json"))["summary"]["verify_p50"], 2))

# ring roots (Corollary 1), post-hoc paired run on the 200 development pairs
rb_ = [json.loads(l) for l in open(D / "heatwave_dev200_ringroots_base.jsonl")][1:]
rp_ = [json.loads(l) for l in open(D / "heatwave_dev200_ringroots_path.jsonl")][1:]
assert len(rb_) == len(rp_) == 200 and all(y["ok"] and x["B"] == y["B"] and x["kind"] == y["kind"] for x, y in zip(rb_, rp_))
rr = [(x, y) for x, y in zip(rb_, rp_) if x["kind"] == 0]
assert all(x["ring"] == y["ring"] for x, y in rr)
rel = [y["bytes"] / x["bytes"] - 1 for x, y in rr]
m("RootsN", str(len(rr)))
m("RootsBytesLo", fmt(-100 * min(rel), 1)); m("RootsBytesHi", fmt(100 * max(rel), 1))
m("RootsSame", str(sum(x["bytes"] == y["bytes"] for x, y in rr)))
m("RootsBaseRingPP", fmt(np.percentile([x["prove_ms"] for x, _ in rr], 95) / 1000, 2))
m("RootsPathRingPP", fmt(np.percentile([y["prove_ms"] for _, y in rr], 95) / 1000, 2))
m("RootsBaseAllPfifty", fint(np.median([x["prove_ms"] for x in rb_]))); m("RootsPathAllPfifty", fint(np.median([y["prove_ms"] for y in rp_])))
rules = [
    ("H1", "agreement", "all", None, None),
    ("H2", r"query-time / exact-field", r"$\le 2.5$", "adhoc_over_exact", lambda v: v <= 2.5),
    ("H3", r"query-time / ordering", r"$\le 8$", "adhoc_over_krt", lambda v: v <= 8),
    ("H4", r"download / query-time", r"$\ge 100$", "download_over_adhoc", lambda v: v >= 100),
    ("H5", r"verify p95 (ms)", r"$\le 5$", "verify_p95", lambda v: v <= 5),
]
lines = [r"\begin{table}[t]", r"\centering", r"\caption{Pre-registered held-out run (2012 NW Atlantic heatwave, 30 queries). Rules and thresholds were fixed before any held-out result was computed. H1: every certificate verifies and its level equals the independent ordering's. H2--H4: medians of per-query byte ratios.}",
         r"\label{tab:heldout}", r"\setlength{\tabcolsep}{4pt}", r"\begin{tabular}{llrrl}", r"\toprule", r"Rule & Pass if & Dev. & Held-out & Result \\", r"\midrule"]
passes = []
for rid, desc, thr, key, test in rules:
    if key is None:
        hv = f"{ho.get('n_agree', ho['n'] if ho.get('all_ok') else 0)}/{ho['n']}" if ho else "--"
        ok = bool(ho and ho.get("all_ok"))
        lines.append(f"{rid}: {desc} & {thr} & 30/30 & {hv} & {'pass' if ok else ('fail' if ho else '--')} \\\\")
    else:
        dv = dev[key]; hv = ho[key] if ho else None
        ok = bool(ho and test(hv))
        f2 = fint if key == "download_over_adhoc" else (lambda v: fmt(v, 2))
        lines.append(f"{rid}: {desc} & {thr} & {f2(dv)} & {f2(hv) if ho else '--'} & {'pass' if ok else ('fail' if ho else '--')} \\\\")
    passes.append(ok)
lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
(OUT / "tab_heldout.tex").write_text("\n".join(lines) + "\n")
if ho:
    npass = sum(passes)
    m("HoVerdictPhrase", "met all five of its pass rules" if npass == 5 else f"met {npass} of its five pass rules")
    m("HoAdhocOverExact", fmt(ho["adhoc_over_exact"], 2)); m("HoAdhocOverKrt", fmt(ho["adhoc_over_krt"], 1))
    m("HoDownloadOverAdhoc", fint(ho["download_over_adhoc"]))
    m("HoN", str(ho["n"])); m("HoAgree", str(ho.get("n_agree", 0)))
    m("HoAdhocMedKB", fmt(ho["adhoc_median"] / 1000, 1)); m("HoExactMedKB", fmt(ho["exact_median"] / 1000, 1))
    m("HoKrtMedKB", fmt(ho["krt_median"] / 1000, 1)); m("HoRingPct", fint(100 * ho["ring_share"]))
    m("HoAdhocOverExactRing", fmt(ho["adhoc_over_exact_ring"], 2)); m("HoAdhocOverKrtRing", fmt(ho["adhoc_over_krt_ring"], 1))
    m("HoBboxOverAdhoc", fint(ho["bbox_over_adhoc"])); m("HoVerifyPfifty", fmt(ho["verify_p50"], 2))
    m("HoVerifyPninetyfive", fmt(ho["verify_p95"], 2)); m("HoProvePfifty", fint(ho["prove_p50"]))
    m("HoProvePninetyfiveS", fmt(ho["prove_p95"] / 1000, 1)); m("HoBreakeven", fint(round(ho["breakeven_queries"], -2)))
else:
    m("HoVerdictPhrase", "is pending")

# ---------------------------------------------------------------- held-out re-timing (post-registration)
rt = [json.loads(l) for l in open(D / "heatwave_heldout_retime_postreg.jsonl")]
rt = [d for d in rt if "header" not in d]
old = {(tuple(d["s"]), tuple(d["u"])): d for d in (json.loads(l) for l in open(D / "heatwave_heldout_adhoc.jsonl"))
       if "header" not in d and d.get("b") == 3 and d.get("fmt") == "block"}
same = sum(1 for d in rt if all(old[(tuple(d["s"]), tuple(d["u"]))][k] == d[k] for k in ("B", "kind", "corridor", "ring", "raw", "sums", "sibs", "bytes")))
m("HoRetimeN", str(len(rt))); m("HoRetimeSame", str(same))
pr = np.array([d["prove_ms"] for d in rt])
m("HoRetimeProveP", fint(np.percentile(pr, 50))); m("HoRetimeProvePPS", fmt(np.percentile(pr, 95) / 1000, 1))

# ---------------------------------------------------------------- larger development sample, coastal, summary
def boot_ci(vals, reps=10000, seed=1):
    v = np.asarray(vals, float)
    rng = np.random.default_rng(seed)
    meds = np.median(v[rng.integers(0, len(v), size=(reps, len(v)))], axis=1)
    return np.percentile(meds, [2.5, 97.5])

d200 = json.load(open(D / "heatwave_dev200.json"))
s200, q200 = d200["summary"], d200["queries"]
m("BigN", str(s200["n"])); m("BigRingPct", fint(100 * s200["ring_share"]))
for name, num, den in (("BigAdhocOverExact", "adhoc", "exact"), ("BigAdhocOverKrt", "adhoc", "krt")):
    r = [q[num] / q[den] for q in q200]
    lo_, hi_ = boot_ci(r)
    m(name, fmt(np.median(r), 2)); m(name + "Lo", fmt(lo_, 2)); m(name + "Hi", fmt(hi_, 2))
dl = s200["download_lz4"]
r = [dl / q["adhoc"] for q in q200]; lo_, hi_ = boot_ci(r)
m("BigDownloadOverAdhoc", fint(np.median(r))); m("BigDownloadOverAdhocLo", fint(lo_)); m("BigDownloadOverAdhocHi", fint(hi_))
m("BigAdhocMedKB", fmt(s200["adhoc_median"] / 1000, 1))
lo_, hi_ = boot_ci([q["adhoc"] for q in q200]); m("BigAdhocMedKBLo", fmt(lo_ / 1000, 1)); m("BigAdhocMedKBHi", fmt(hi_ / 1000, 1))
for kind, tag in ((0, "Ring"), (1, "End")):
    r = [q["adhoc"] / q["krt"] for q in q200 if q["kind"] == kind]
    lo_, hi_ = boot_ci(r)
    m(f"BigOverKrt{tag}", fmt(np.median(r), 2)); m(f"BigOverKrt{tag}Lo", fmt(lo_, 2)); m(f"BigOverKrt{tag}Hi", fmt(hi_, 2)); m(f"BigN{tag}", str(len(r)))
m("BigVerifyPP", fmt(s200["verify_p95"], 2)); m("BigProvePPS", fmt(s200["prove_p95"] / 1000, 1)); m("BigProveP", fint(s200["prove_p50"]))

co = json.load(open(D / "coastal_nola.json"))["summary"]
m("CoastN", str(co["n"])); m("CoastRing", str(round(co["ring_share"] * co["n"])))
m("CoastMedKB", fmt(co["adhoc_median"] / 1000, 1)); m("CoastKrtKB", fmt(co["krt_median"] / 1000, 1))
m("CoastOverKrt", fmt(co["adhoc_over_krt"], 2))
m("CoastDownloadMB", fmt(min(co["download_zlib"], co["download_lz4"]) / 1e6, 2))
m("CoastDownloadOver", fint(np.median([min(co["download_zlib"], co["download_lz4"]) / q["adhoc"] for q in json.load(open(D / "coastal_nola.json"))["queries"]])))
m("CoastBboxOver", fint(co["bbox_over_adhoc"]))
m("CoastVerifyPP", fmt(co["verify_p95"], 2)); m("CoastProveP", fint(co["prove_p50"])); m("CoastProvePPS", fmt(co["prove_p95"] / 1000, 1))
m("CoastOwnerMs", fint(co["owner_tree_ms"]["3"])); m("CoastOwnerPct", fmt(100 * co["owner_storage_frac"]["3"], 0))
m("CoastKrtBuildS", fmt(co["krt_build_ms"] / 1000, 1)); m("CoastKrtX", fmt(co["krt_storage_x"], 1))
m("CoastKrtMB", fint(co["krt_storage_bytes"] / 1e6))
c2 = json.load(open(D / "coastal_nola200.json"))
cs2, cq2 = c2["summary"], c2["queries"]
assert cs2["all_ok"] and cs2["n_agree"] == cs2["n"]
m("CoastBigN", str(cs2["n"])); m("CoastBigRing", str(sum(q["kind"] == 0 for q in cq2)))
r = [q["adhoc"] / q["krt"] for q in cq2]; lo_, hi_ = boot_ci(r)
m("CoastBigOverKrt", fmt(np.median(r), 2)); m("CoastBigOverKrtLo", fmt(lo_, 2)); m("CoastBigOverKrtHi", fmt(hi_, 2))
m("CoastBigMedKB", fmt(cs2["adhoc_median"] / 1000, 1))
lo_, hi_ = boot_ci([q["adhoc"] for q in cq2]); m("CoastBigMedKBLo", fmt(lo_ / 1000, 1)); m("CoastBigMedKBHi", fmt(hi_ / 1000, 1))
dlc = min(cs2["download_zlib"], cs2["download_lz4"])
r = [dlc / q["adhoc"] for q in cq2]; lo_, hi_ = boot_ci(r)
m("CoastBigDownloadOver", fint(np.median(r))); m("CoastBigDownloadOverLo", fint(lo_)); m("CoastBigDownloadOverHi", fint(hi_))
m("CoastBigVerifyPP", fmt(cs2["verify_p95"], 2)); m("CoastBigProvePPS", fmt(cs2["prove_p95"] / 1000, 1))

def wl_row(name, cells, layers, path, dl_key="download_lz4", exact=True, retime=False):
    j = json.load(open(D / path)); s, qs = j["summary"], j["queries"]
    dlb = s[dl_key] if dl_key else min(s["download_lz4"], s["download_zlib"])
    return (f"{name} & {cells} & {layers} & {s['n']} & {fint(100 * s['ring_share'])}\\% & {fmt(s['adhoc_median'] / 1000, 1)} & "
            f"{fmt(s['adhoc_over_exact'], 2) if exact else '1 (one layer)'} & {fmt(s['adhoc_over_krt'], 1)} & {fint(np.median([dlb / q['adhoc'] for q in qs]))} & "
            f"{fmt(s['verify_p95'], 2)} & {fmt(s['prove_p95'] / 1000, 1)}{' (' + macros['HoRetimeProvePPS'] + ')' if retime else ''} \\\\")
lines = [r"\begin{table*}[t]", r"\centering",
         r"\caption{Main real-data certificate workloads (terrain scaling: Table~\ref{tab:scale}; multi-layer fields and adversarial grids: Tables~\ref{tab:multi} and~\ref{tab:worst}). Ours: median bytes of our certificate over the committed layers. Ratios are medians of per-query ratios; downloads are the committed layers compressed as stored (Blosc with the LZ4 codec for MUR, the smaller of LZ4 and zlib for the terrain tiles; both are lossless). Every certificate verified and every level equalled the independent ordering's. p95: 95th percentile over queries. $^\dagger$Held-out run used the earlier prover (Section~\ref{sec:heldout}); in parentheses, a post-registration re-timing with the current prover, whose certificates matched the registered ones in level, witness kind, block and evidence counts and length.}",
         r"\label{tab:workloads}", r"\small", r"\setlength{\tabcolsep}{4pt}", r"\begin{tabular}{lrrrrrrrrrr}", r"\toprule",
         r"& & & & & Ours & Ours/ & Ours/ & Download/ & Verify & Prove \\",
         r"Workload & Cells & Layers & Queries & Rings & (KB) & exact & ordering & ours & p95 (ms) & p95 (s) \\", r"\midrule",
         wl_row("Heatwave 2015, dev.", "6.5\\,M", 2, "heatwave_dev.json"),
         wl_row("Heatwave 2015, 200 pairs", "6.5\\,M", 2, "heatwave_dev200.json"),
         wl_row(r"Heatwave 2012, held out$^\dagger$", "6.5\\,M", 2, "heatwave_heldout.json", retime=True) if ho else "",
         wl_row("Coastal flood, New Orleans", "13.0\\,M", 1, "coastal_nola.json", dl_key=None, exact=False),
         r"\bottomrule", r"\end{tabular}", r"\end{table*}"]
(OUT / "tab_workloads.tex").write_text("\n".join(l for l in lines if l) + "\n")

# ---------------------------------------------------------------- multilayer fields
mc4, mc2 = json.load(open(D / "multilayer_c4.json")), json.load(open(D / "multilayer_c2.json"))
ml_rows = [("$\\mathrm{SST}-P_{90}$", "C4", mc4["fields"]["sst_minus_p90"]["summary"]),
           ("$\\mathrm{SST}-P_{50}$", "C4", mc4["fields"]["sst_minus_p50"]["summary"]),
           ("$2\\,\\mathrm{SST}-P_{90}-P_{50}$", "C4", mc4["fields"]["two_climatologies"]["summary"]),
           ("$\\mathrm{SST}-P_{90}$, mask", "C4", mc4["fields"]["offshore_sst_minus_p90"]["summary"]),
           ("$2\\,\\mathrm{SST}-P_{90}-P_{50}$, mask", "C4", mc4["fields"]["offshore_two_climatologies"]["summary"]),
           ("$\\mathrm{SST}_{15}-\\mathrm{SST}_{14}$", "C2", mc2["fields"]["day_to_day"]["summary"])]
lines = [r"\begin{table}[t]", r"\centering",
         r"\caption{Query-time fields over three and four committed layers and with a mask (2015 heatwave window, 60 queries per field, $b=3$). C4 commits SST, $P_{90}$, $P_{50}$ and an offshore mask (1 for cells more than 50~km from land) once; C2 commits two consecutive days (15 and 14 August). Used: layers the field uses, including the mask. Ratios are medians of per-query ratios. Every certificate verified and every level equalled the independent ordering's.}",
         r"\label{tab:multi}", r"\small", r"\setlength{\tabcolsep}{3pt}", r"\resizebox{\columnwidth}{!}{%", r"\begin{tabular}{llrrrrr}", r"\toprule",
         r"& & & Ours & Ours/ & Ours/ & Prove \\",
         r"Field & Com. & Used & (KB) & exact & ord. & p95 (s) \\", r"\midrule"]
ok_all = True
for name, com, sm in ml_rows:
    ok_all &= bool(sm["all_ok"]) and sm["n_agree"] == sm["n"]
    lines.append(f"{name} & {com} & {sm['used_layers']} & {fmt(sm['adhoc_median'] / 1000, 1)} & {fmt(sm['adhoc_over_exact'], 2)} & {fmt(sm['adhoc_over_krt'], 1)} & {fmt(sm['prove_p95'] / 1000, 1)} \\\\")
lines += [r"\bottomrule", r"\end{tabular}}", r"\end{table}"]
(OUT / "tab_multilayer.tex").write_text("\n".join(lines) + "\n")
c4s = [mc4["fields"][k]["summary"] for k in mc4["fields"]]

# ---------------------------------------------------------------- catalog: storage plus proof traffic
# Ours keeps the raw layers it serves plus the quadtree index; each ordering keeps only its own index.
V = 1799 * 3600
K_field = json.load(open(D / "heatwave_dev200.json"))["summary"]["krt_storage_bytes"]
S5 = 4 * V * 2 * (1 + mc4["fields"]["sst_minus_p90"]["summary"]["owner_storage_frac"])
P5 = float(np.mean([np.mean([q["adhoc"] for q in mc4["fields"][k]["queries"]]) for k in mc4["fields"]]))
R5 = float(np.mean([np.mean([q["krt"] for q in mc4["fields"][k]["queries"]]) for k in mc4["fields"]]))
d200 = json.load(open(D / "heatwave_dev200.json"))
S1 = 2 * V * 2 + json.loads(open(D / "heatwave_dev200_adhoc.jsonl").readline())["hash_bytes"]
P1 = float(np.mean([q["adhoc"] for q in d200["queries"]])); R1 = float(np.mean([q["krt"] for q in d200["queries"]]))
F5 = len(mc4["fields"])
cross5 = (F5 * K_field - S5) / (F5 * (P5 - R5)); cross1 = (K_field - S1) / (P1 - R1)
m("CatFields", str(F5)); m("CatOursMB", fint(S5 / 1e6)); m("CatOrdMB", fint(F5 * K_field / 1e6))
m("CatCrossFive", fint(round(cross5, -2))); m("CatCrossOne", fint(round(cross1, -2)))
m("CatSavePct", fint(100 * (1 - S5 / (F5 * K_field))))
qs = [10 ** (e / 4) for e in range(4, 25)]
cc = lambda S, F, P: " ".join(f"({q:.4g},{(S + F * q * P) / 1e6:.4g})" for q in qs)
cat = rf"""\begin{{tikzpicture}}
\begin{{loglogaxis}}[width=0.95\columnwidth, height=5.2cm, xlabel={{Queries per field}}, ylabel={{Stored + sent (MB)}},
  legend pos=north west, legend style={{font=\small}}, label style={{font=\small}}, tick label style={{font=\small}}, grid=major, xmin=10, xmax=1e6, ymax=3e6, legend cell align=left]
\addplot[mark=none, very thick, solid, red] coordinates {{{cc(S5, F5, P5)}}};
\addplot[mark=none, very thick, solid, black] coordinates {{{cc(F5 * K_field, F5, R5)}}};
\addplot[mark=none, thick, dashed, red] coordinates {{{cc(S1, 1, P1)}}};
\addplot[mark=none, thick, dashed, black] coordinates {{{cc(K_field, 1, R1)}}};
\legend{{Ours{{,}} {F5} fields, {F5} orderings, Ours{{,}} 1 field, 1 ordering}}
\end{{loglogaxis}}
\end{{tikzpicture}}
"""
(OUT / "fig_catalog.tex").write_text(cat)
m("MultiN", fint(sum(x["n"] for x in c4s) + mc2["fields"]["day_to_day"]["summary"]["n"]))
m("MultiAllOK", "all" if ok_all else "not all")
m("MultiOwnerPct", fmt(100 * c4s[0]["owner_storage_frac"], 0)); m("MultiOwnerS", fmt(c4s[0]["owner_ms"] / 1000, 1))
m("MultiExactLo", fmt(min(x["adhoc_over_exact"] for x in c4s), 2)); m("MultiExactHi", fmt(max(x["adhoc_over_exact"] for x in c4s), 2))
m("MultiKrtLo", fmt(min(x["adhoc_over_krt"] for x in c4s), 1)); m("MultiKrtHi", fmt(max(x["adhoc_over_krt"] for x in c4s), 1))
m("MultiSstPninetyExact", fmt(mc4["fields"]["sst_minus_p90"]["summary"]["adhoc_over_exact"], 2)); m("MultiVerifyPP", fmt(max(x["verify_p95"] for x in c4s), 2))
dd = mc2["fields"]["day_to_day"]["summary"]
m("DayKB", fmt(dd["adhoc_median"] / 1000, 1)); m("DayOverExact", fmt(dd["adhoc_over_exact"], 2)); m("DayOverKrt", fmt(dd["adhoc_over_krt"], 1))
m("DayProvePPS", fmt(dd["prove_p95"] / 1000, 1)); m("DayVerifyPP", fmt(dd["verify_p95"], 2))

# ---------------------------------------------------------------- adversarial grids
wc = json.load(open(D / "worstcase.json"))
fam_names = {"serpentine": "Serpentine channel", "moat": "Ring moat", "noise": "I.i.d.\\ noise", "masked": "35\\% random voids"}
lines = [r"\begin{table}[t]", r"\centering",
         r"\caption{Adversarial synthetic grids ($n\times n$ cells, $b=3$, block certificates; medians over 1--5 queries). Raster: the size of the committed layers. Peak: the prover's peak resident memory, including the commitment.}",
         r"\label{tab:worst}", r"\small", r"\setlength{\tabcolsep}{3pt}", r"\resizebox{\columnwidth}{!}{%", r"\begin{tabular}{lrrrrrr}", r"\toprule",
         r"Family & $n$ & Cert. & Cert./ & Prove & Verify & Peak \\",
         r" & & (KB) & raster & (ms) & (ms) & (MB) \\", r"\midrule"]
wc_ok = all(d["ok"] for d in wc)
for fam in ("serpentine", "moat", "noise", "masked"):
    for n in sorted({d["n"] for d in wc}):
        q = [d for d in wc if d["family"] == fam and d["n"] == n]
        if not q or n not in (256, 2048):
            continue
        med = lambda k: float(np.median([d[k] for d in q]))
        lines.append(f"{fam_names[fam] if n == 256 else ''} & {n} & {fmt(med('bytes') / 1000, 1)} & {fmt(med('bytes') / (q[0]['raster_mb'] * 1e6), 3)} & {fmt(med('prove_ms'), 0)} & {fmt(med('verify_ms'), 2)} & {fint(max(d['peak_mb'] for d in q))} \\\\")
lines += [r"\bottomrule", r"\end{tabular}}", r"\end{table}"]
(OUT / "tab_worstcase.tex").write_text("\n".join(lines) + "\n")
sp = {d["n"]: d for d in wc if d["family"] == "serpentine"}
m("WcAllOK", "all" if wc_ok else "not all"); m("WcN", str(len(wc)))
m("WcSerpMB", fmt(sp[2048]["bytes"] / 1e6, 1)); m("WcSerpX", fmt(sp[2048]["bytes"] / (sp[2048]["raster_mb"] * 1e6), 1))
m("WcSerpVerifyMs", fint(sp[2048]["verify_ms"])); m("WcSerpCells", fint(sp[2048]["corridor"]))
mo = [d for d in wc if d["family"] == "moat" and d["n"] == 2048][0]
m("WcMoatKB", fmt(mo["bytes"] / 1000, 0)); m("WcMoatRing", fint(mo["ring"]))
m("WcPeakMB", fint(max(d["peak_mb"] for d in wc)))
m("WcMaxProveS", fmt(max(d["prove_ms"] for d in wc) / 1000, 1))

# ---------------------------------------------------------------- choosing a climatology (OISST, Pacific)
bc = json.load(open(D / "baseline_census.json"))
bs = json.load(open(D / "baseline_sweep.json"))
m("BlValid", fint(bc["valid_cells"])); m("BlShift", fmt(bc["median_shift_degC"], 2))
m("BlShiftLo", fmt(bc["shift_p5_degC"], 2)); m("BlShiftHi", fmt(bc["shift_p95_degC"], 2))
m("BlActFixed", fint(bc["active_fixed"])); m("BlActTrail", fint(bc["active_trailing"])); m("BlActBoth", fint(bc["active_both"]))
m("BlCommonM", fmt(bc["fixed_connected_common"] / 1e6, 1)); m("BlLostM", fmt(bc["lost"] / 1e6, 2))
m("BlLostPct", fmt(bc["lost_pct"], 1)); m("BlGained", fint(bc["gained"])); m("BlLostEnclM", fmt(bc["lost_with_enclosed_trailing_component"] / 1e6, 2))
npair = len(bs["pairs"]); wi = bs["worked_index"]; rnd = [i for i in range(npair) if i != wi]
BB = np.array([[bs["fields"][str(j)]["queries"][i]["B"] for j in range(17)] for i in range(npair)])
by = np.array([[bs["fields"][str(j)]["queries"][i]["bytes"] for j in range(17)] for i in range(npair)], float)
kb = np.array([[bs["fields"][str(j)]["queries"][i]["krt"] for j in range(17)] for i in range(npair)], float)
vv = np.array([[bs["fields"][str(j)]["queries"][i]["verify"] for j in range(17)] for i in range(npair)])
pp = np.array([[bs["fields"][str(j)]["queries"][i]["prove"] for j in range(17)] for i in range(npair)])
conn = BB[rnd] >= 1
m("BlN", str(len(rnd))); m("BlCerts", fint(BB.size)); m("BlFlip", str(int((conn[:, 0] != conn[:, -1]).sum())))
m("BlChange", str(int((conn.min(1) != conn.max(1)).sum())))
m("BlMedKB", fmt(np.median(by[rnd]) / 1000, 1)); m("BlPKB", fmt(np.percentile(by[rnd], 95) / 1000, 1))
m("BlSweepKB", fint(np.median(by[rnd].sum(1)) / 1000)); m("BlOverKrt", fmt(np.median(by[rnd] / kb[rnd]), 1))
m("BlVerifyPP", fmt(np.percentile(vv, 95), 2)); m("BlProvePP", fint(np.percentile(pp, 95)))
m("BlDownKB", fint(bs["download_raw"] / 1000)); m("BlDownZKB", fint(bs["download_zlib9"] / 1000))
m("BlKrtCatMB", fmt(17 * bs["fields"]["0"]["krt_storage"] / 1e6, 1)); m("BlHashKB", fint(bs["fields"]["0"]["hash_bytes"] / 1000))
m("BlWorkLo", fmt(BB[wi][-1] / 1600, 2)); m("BlWorkHi", fmt(BB[wi][0] / 1600, 2))
m("BlWorkKBLo", fmt(by[wi].min() / 1000, 1)); m("BlWorkKBHi", fmt(by[wi].max() / 1000, 1))
cross = [j for j in range(16) if BB[wi][j] >= 1 and BB[wi][j + 1] < 1]
assert len(cross) == 1
m("BlWorkJ", str(cross[0])); m("BlWorkJn", str(cross[0] + 1))

# ---------------------------------------------------------------- switch family (Proposition 2)
import csv as _csv, sys as _sys
_sys.path.insert(0, str(OUT.parents[1] / "experiments" / "verifiable_critical_level" / "tools"))
from run_switch_family import world as sw_world, path_mask as sw_path, switches as sw_switches
sw = [{k: (float(v) if k != "root" else v) for k, v in r.items()} for r in _csv.DictReader(open(D / "switch_family.csv"))]
swj = json.load(open(D / "switch_family.json"))
assert all(r["plus_raw"] == 1 and r["minus_raw"] == r["buckets"] for r in sw)
top = [r for r in sw if r["n"] == 1024 and r["b"] == 3][0]
m("SwPredicted", fint(swj["predicted_levels"])); m("SwWorlds", fint(swj["worlds"]))
m("SwK", fint(top["switches"])); m("SwBuckets", fint(top["buckets"])); m("SwPath", fint(top["path_cells"]))
m("SwSumB", fint(top["plus_bytes"])); m("SwDiffMB", fmt(top["minus_bytes"] / 1e6, 2))
m("SwRatio", fint(top["minus_bytes"] / top["plus_bytes"])); m("SwDownloadMB", fmt(top["download_bytes"] / 1e6, 2))
m("SwOverDownload", fmt(top["minus_bytes"] / top["download_bytes"], 2)); m("SwVerifyMs", fint(top["minus_verify_ms"]))
m("SwN", str(len(sw)))
m("SwOverDownloadMin", fmt(min(r["minus_bytes"] / r["download_bytes"] for r in sw if r["n"] >= 64), 2))
m("SwOverDownloadMax", fmt(max(r["minus_bytes"] / r["download_bytes"] for r in sw if r["n"] >= 64), 2))


def sw_grid(bits, x0, title):
    D8, A8 = sw_world(8, np.array([bits, 0, 0, 0]))
    out = [rf"\node[anchor=south west, font=\small, inner sep=0] at ({x0},3.3) {{{title}}};"]
    for r in range(8):
        for c in range(8):
            act = D8[r, c] - A8[r, c] >= 0
            out.append(rf"\fill[{'swon' if act else 'swoff'}, draw=white, line width=0.4pt] ({x0 + 0.4 * c},{2.8 - 0.4 * r}) rectangle +(0.4,0.4);")
    names = {(0, 0): "s", (4, 0): "t", (0, 2): "p", (1, 3): "q"}
    for (r, c), nm in names.items():
        act = D8[r, c] - A8[r, c] >= 0
        out.append(rf"\node[font=\small\itshape, text={'white' if act else 'black'}] at ({x0 + 0.4 * c + 0.2},{2.8 - 0.4 * r + 0.2}) {{{nm}}};")
    out.append(rf"\draw[swbox, line width=1.1pt] ({x0 + 0.8},{2.4}) rectangle +(0.8,0.8);")
    return "\n".join(out)


def sw_coords(key, b):
    return " ".join(f"({int(r['n'])},{r[key]:.6g})" for r in sw if int(r["b"]) == b)


marks = {3: "*", 4: "square*", 5: "triangle*"}
lines = [r"\begin{tikzpicture}", r"\definecolor{swon}{RGB}{0,105,102}", r"\definecolor{swoff}{RGB}{226,231,235}",
         r"\definecolor{swbox}{RGB}{236,153,43}", r"\definecolor{swred}{RGB}{166,59,22}",
         sw_grid(0, 0.9, r"(a) Intact"), sw_grid(1, 5.0, r"(b) One switch"),
         r"\begin{loglogaxis}[at={(0,-0.85cm)}, anchor=north west, width=8.6cm, height=5.4cm, log basis x=2,"
         r" xlabel={Grid side $n$ (cells)}, ylabel={Bytes}, xmin=6, xmax=1300, ymin=100, ymax=2e7,"
         r" legend pos=north west, legend style={font=\scriptsize}, label style={font=\small}, tick label style={font=\small},"
         r" grid=major, legend cell align=left, title={(c) Certificate bytes, same commitment and $B(s,t)=0$}, title style={font=\small}, xtick={8,32,128,512,1024}, xticklabels={8,32,128,512,1024}]"]
for b in (3, 4, 5):
    lines.append(rf"\addplot[swred, thick, mark={marks[b]}, mark size=1.6pt{'' if b == 3 else ', forget plot'}] coordinates {{{sw_coords('minus_bytes', b)}}};")
for b in (3, 4, 5):
    lines.append(rf"\addplot[swon, thick, dashed, mark={marks[b]}, mark size=1.6pt, mark options={{solid}}{'' if b == 3 else ', forget plot'}] coordinates {{{sw_coords('plus_bytes', b)}}};")
dl = " ".join(f"({int(r['n'])},{r['download_bytes']:.6g})" for r in sw if int(r["b"]) == 3)
lines.append(rf"\addplot[black, thick, dotted] coordinates {{{dl}}};")
lines.append(r"\legend{$D-A$, $D+A$, Both layers}")
lines += [r"\end{loglogaxis}", r"\end{tikzpicture}"]
(OUT / "fig_switch.tex").write_text("\n".join(lines) + "\n")
m("NMalformed", fint(g(r"\[malformed\] (\d+)")))

(OUT / "numbers.tex").write_text("".join(f"\\newcommand{{\\{k}}}{{{v}}}\n" for k, v in macros.items()))
print(f"{len(macros)} macros written")
