"""Generate numbers.tex, the tables and the figure sources from the raw results in data/.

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


def boldhead(text):
    """Bold the column-heading rows (between \\toprule and the first \\midrule) of a generated table."""
    out, inhead = [], False
    for ln in text.split("\n"):
        if ln.strip() == r"\toprule":
            inhead = True
        elif ln.strip().startswith(r"\midrule"):
            inhead = False
        elif inhead and ln.rstrip().endswith(r"\\") and not ln.lstrip().startswith(r"\cmidrule"):
            cells = ln.rstrip()[:-2].split("&")
            new = []
            for c in cells:
                t = c.strip()
                mm = re.match(r"^(\\multicolumn\{[^}]*\}\{[^}]*\})\{(.*)\}$", t)
                if mm:
                    t = mm.group(1) + "{\\bfseries " + mm.group(2) + "}"
                elif t:
                    t = "{\\bfseries " + t + "}"
                new.append(t)
            ln = " & ".join(new) + r" \\"
        out.append(ln)
    return "\n".join(out)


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
m("DevRingKB", fmt(dev["adhoc_ring"] / 1000, 1)); m("DevEndKB", fmt(dev["adhoc_end"] / 1000, 1))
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
m("DevProvePP", fmt(dev["prove_p95"] / 1000, 1))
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
         r"\caption{Heatwave development workload: 30 queries on $\mathrm{SST}-P_{90}$, $1799\times3600$ cells. Certificate sizes are medians in kB over %d ring and %d endpoint-decided queries. Owner columns give the trusted work and storage the owner must provide.}" % (round(dev["ring_share"] * dev["n"]), dev["n"] - round(dev["ring_share"] * dev["n"])),
         r"\label{tab:heat}", r"\begin{tabular}{lrrrll}", r"\toprule",
         r"Method & All & Ring & Endpoint & Owner work for a new field & Owner storage \\", r"\midrule"]
for row in heat_rows(dev):
    lines.append(" & ".join(row) + r" \\")
lines += [r"\bottomrule", r"\end{tabular}", r"\end{table*}"]
(OUT / "tab_heatwave.tex").write_text(boldhead("\n".join(lines) + "\n"))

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
         r"\caption{Resolution scaling on terrain tile N46E012 (Dolomites): the same 20 geographic query pairs at four strides. Each row uses one commitment, at the bucket level $b$ with the smallest median block certificate, for every number in the row except the tile size, which uses its own best $b$ (given in parentheses). Ord.\ is the precomputed ordering. Block (p95) gives the 95th-percentile size in parentheses, and p50/p95 are the median and 95th percentile over queries. Block/Ord.\ is the median of per-query ratios, so it can differ from the ratio of the medians. Owner build gives time and, for ours, storage as a share of the raster.}",
         r"\label{tab:scale}", r"\small", r"\setlength{\tabcolsep}{4pt}", r"\begin{tabular}{rrrrrrrrrrr}", r"\toprule",
         r"& & \multicolumn{3}{c}{Median certificate bytes} & & \multicolumn{2}{c}{Ours, ms} & \multicolumn{2}{c}{Owner build} & \\", r"\cmidrule(lr){3-5}\cmidrule(lr){7-8}\cmidrule(lr){9-10}", r"Grid & $b$ & Block (p95) & Tile & Ord. & Block/Ord. & Prove p50/p95 & Verify p50 & Ours & Ord. & Ord. storage \\", r"\midrule"]
for x in rows:
    lines.append(f"${x['n']}^2$ & {x['b']} & {fint(x['blk'])} ({fint(x['blk95'])}) & {fint(x['tile'])} ({x['bt']}) & {fint(x['krt'])} & {fmt(x['bk'], 2)} & "
                 f"{fint(x['p50'])} / {fint(x['p95'])} & {fmt(x['v50'], 2)} & {fint(x['own_ms'])} ms, {fmt(x['own_pct'], 1)}\\% & {fint(x['krt_ms'])} ms & {fmt(x['krt_x'], 1)}$\\times$ \\\\")
lines += [r"\bottomrule", r"\end{tabular}", r"\end{table*}"]
(OUT / "tab_scaling.tex").write_text(boldhead("\n".join(lines) + "\n"))
lo, hi = rows[0], rows[-1]
m("ScaleBlockGrowth", fmt(hi["blk"] / lo["blk"], 2))
tiles = [x for x in rows if x["tile"]]
m("ScaleTileGrowth", fmt(tiles[-1]["tile"] / tiles[0]["tile"], 2))
m("ScaleTileOverBlockLo", fmt(tiles[0]["tb"], 2)); m("ScaleTileOverBlockHi", fmt(tiles[-1]["tb"], 2))
m("ScaleKrtLo", fint(min(x["krt"] for x in rows))); m("ScaleKrtHi", fint(max(x["krt"] for x in rows)))
m("ScaleBlockOverKrtLo", fmt(min(x["bk"] for x in rows), 2)); m("ScaleBlockOverKrtHi", fmt(max(x["bk"] for x in rows), 2))
m("ScaleOwnerMs", fint(hi["own_ms"])); m("ScaleOwnerPct", fmt(hi["own_pct"], 1))
m("ScaleProvePPS", fmt(max(x["p95"] for x in rows) / 1000, 1)); m("ScaleB", str(hi["b"]))
m("ScaleKrtBuildMs", fint(hi["krt_ms"])); m("ScaleKrtX", fmt(hi["krt_x"], 1))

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
                 ("coastal_nola_krt_serialized.jsonl", "coastal_nola_krt.jsonl"),
                 ("coastal_nola200_krt.jsonl", "coastal_nola200_krt.jsonl")):
    a = [json.loads(l) for l in open(D / new)][1:]
    b = [json.loads(l) for l in open(D / old)][1:]
    assert len(a) == len(b) and all(x["verified"] and x["serialized"] == y["bytes"] and x["B"] == y["B"] for x, y in zip(a, b))
    ser += len(a)
m("KrtSerN", str(ser))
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
end_ = [(x, y) for x, y in zip(rb_, rp_) if x["kind"] != 0]
m("RootsBaseEndP", fint(np.median([x["prove_ms"] for x, _ in end_]))); m("RootsPathEndP", fint(np.median([y["prove_ms"] for _, y in end_])))
m("RootsBaseAllPfifty", fint(np.median([x["prove_ms"] for x in rb_]))); m("RootsPathAllPfifty", fint(np.median([y["prove_ms"] for y in rp_])))
rules = [
    ("H1", "agreement", "all", None, None),
    ("H2", r"query-time / exact-field", r"$\le 2.5$", "adhoc_over_exact", lambda v: v <= 2.5),
    ("H3", r"query-time / ordering", r"$\le 8$", "adhoc_over_krt", lambda v: v <= 8),
    ("H4", r"download / query-time", r"$\ge 100$", "download_over_adhoc", lambda v: v >= 100),
    ("H5", r"verify p95 (ms)", r"$\le 5$", "verify_p95", lambda v: v <= 5),
]
lines = [r"\begin{table}[t]", r"\centering", r"\caption{Pre-registered held-out run (2012 northwest Atlantic heatwave, 30 queries). Rules and thresholds were fixed before any held-out result was computed. H1: every certificate verifies, and its level equals the independent ordering's. H2--H4: medians of per-query byte ratios. Dev.: current prover (H5 was registered with 0.58, from the earlier prover).}",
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
(OUT / "tab_heldout.tex").write_text(boldhead("\n".join(lines) + "\n"))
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

# held-out 95% bootstrap intervals (descriptive, computed after the run; not part of the pass rules)
def _boot(vals, reps=10000, seed=1):
    v = np.asarray(vals, float); rng = np.random.default_rng(seed)
    return np.percentile(np.median(v[rng.integers(0, len(v), size=(reps, len(v)))], axis=1), [2.5, 97.5])
if ho:
    hq = json.load(open(ho_path))["queries"]
    lo_, hi_ = _boot([q["adhoc"] for q in hq]); m("HoAdhocMedKBLo", fmt(lo_ / 1000, 1)); m("HoAdhocMedKBHi", fmt(hi_ / 1000, 1))
    lo_, hi_ = _boot([q["adhoc"] / q["exact"] for q in hq]); m("HoAdhocOverExactLo", fmt(lo_, 2)); m("HoAdhocOverExactHi", fmt(hi_, 2))
    lo_, hi_ = _boot([q["adhoc"] / q["krt"] for q in hq]); m("HoAdhocOverKrtLo", fmt(lo_, 1)); m("HoAdhocOverKrtHi", fmt(hi_, 1))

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
m("BigBboxOver", fint(s200["bbox_over_adhoc"])); m("BigDownBreak", fint(round(dl / np.mean([q["adhoc"] for q in q200]), -1)))
m("BigVerifyPP", fmt(s200["verify_p95"], 2)); m("BigProvePPS", fmt(s200["prove_p95"] / 1000, 1)); m("BigProveP", fint(s200["prove_p50"]))

co = json.load(open(D / "coastal_nola.json"))["summary"]
m("CoastN", str(co["n"])); m("CoastRing", str(round(co["ring_share"] * co["n"])))
m("CoastMedKB", fmt(co["adhoc_median"] / 1000, 1)); m("CoastKrtKB", fmt(co["krt_median"] / 1000, 1))
m("CoastOverKrt", fmt(co["adhoc_over_krt"], 1))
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
    return (f"{name} & {cells} & {s['n']} & {fint(100 * s['ring_share'])}\\% & {fmt(s['adhoc_median'] / 1000, 1)} & "
            f"{fmt(s['adhoc_over_exact'], 2) if exact else '1'} & {fmt(s['adhoc_over_krt'], 1)} & {fint(np.median([dlb / q['adhoc'] for q in qs]))} & "
            f"{fmt(s['verify_p95'], 2)} & {fmt(s['prove_p95'] / 1000, 1)}{' (' + macros['HoRetimeProvePPS'] + ')' if retime else ''} \\\\")
lines = [r"\begin{table*}[t]", r"\centering",
         r"\caption{Main workloads. Ours: median size of our certificate. Ours/exact and Ours/ordering: medians of per-query ratios to our certificate for the field committed as its own layer and to the ordering's proof. Download: the compressed layers. Every certificate verified, and every level matched an independent computation. The coastal runs (Coast) use one layer, all others two. p95: 95th percentile. No ordering was built for the large map. $^\dagger$Earlier prover. In parentheses: later re-timing with the current prover, which gave identical certificates.}",
         r"\label{tab:workloads}", r"\small", r"\setlength{\tabcolsep}{4pt}", r"\begin{tabular}{lrrrrrrrrr}", r"\toprule",
         r"& & & & Ours & Ours/ & Ours/ & Download/ & Verify & Prove \\",
         r"Workload & Cells & Queries & Rings & (kB) & exact & ordering & ours & p95 (ms) & p95 (s) \\", r"\midrule",
         wl_row("MUR 2015, first 30 random pairs", "6.5\\,M", 2, "heatwave_dev.json"),
         wl_row("MUR 2015, 200 random pairs", "6.5\\,M", 2, "heatwave_dev200.json"),
         "@@BUOYS@@",
         wl_row(r"MUR 2012, held out, 30 random pairs$^\dagger$", "6.5\\,M", 2, "heatwave_heldout.json", retime=True) if ho else "",
         wl_row("Coast, first 30 random pairs", "13.0\\,M", 1, "coastal_nola.json", dl_key=None, exact=False),
         wl_row("Coast, 200 random pairs", "13.0\\,M", 1, "coastal_nola200.json", dl_key=None, exact=False),
         r"\bottomrule", r"\end{tabular}", r"\end{table*}"]
workload_lines = [l for l in lines if l]  # written at the end, with the buoy rows

# ---------------------------------------------------------------- multilayer fields
mc4, mc2 = json.load(open(D / "multilayer_c4.json")), json.load(open(D / "multilayer_c2.json"))
ml_rows = [("$\\mathrm{SST}-P_{90}$", "C4", mc4["fields"]["sst_minus_p90"]["summary"]),
           ("$\\mathrm{SST}-P_{50}$", "C4", mc4["fields"]["sst_minus_p50"]["summary"]),
           ("$2\\,\\mathrm{SST}-P_{90}-P_{50}$", "C4", mc4["fields"]["two_climatologies"]["summary"]),
           ("$\\mathrm{SST}-P_{90}$, mask", "C4", mc4["fields"]["offshore_sst_minus_p90"]["summary"]),
           ("$2\\,\\mathrm{SST}-P_{90}-P_{50}$, mask", "C4", mc4["fields"]["offshore_two_climatologies"]["summary"]),
           ("$\\mathrm{SST}_{15}-\\mathrm{SST}_{14}$", "C2", mc2["fields"]["day_to_day"]["summary"])]
lines = [r"\begin{table}[t]", r"\centering",
         r"\caption{Query-time fields over two to four committed layers, with and without a mask (2015 heatwave window, 60 queries per field, $b=3$). C4 commits SST, $P_{90}$, $P_{50}$, and an offshore mask (1 for cells more than 50 cells from land or missing data) once, and C2 commits two consecutive days (15 and 14 August). Com.: the commitment used. Used: layers the field uses, including the mask. Ours/exact and Ours/ord.: our size divided by the size of the exact-field certificate and of the ordering's proof (medians of per-query ratios).}",
         r"\label{tab:multi}", r"\small", r"\setlength{\tabcolsep}{3pt}", r"\resizebox{\columnwidth}{!}{%", r"\begin{tabular}{llrrrrr}", r"\toprule",
         r"& & & Ours & Ours/ & Ours/ & Prove \\",
         r"Field & Com. & Used & (kB) & exact & ord. & p95 (s) \\", r"\midrule"]
ok_all = True
for name, com, sm in ml_rows:
    ok_all &= bool(sm["all_ok"]) and sm["n_agree"] == sm["n"]
    lines.append(f"{name} & {com} & {sm['used_layers']} & {fmt(sm['adhoc_median'] / 1000, 1)} & {fmt(sm['adhoc_over_exact'], 2)} & {fmt(sm['adhoc_over_krt'], 1)} & {fmt(sm['prove_p95'] / 1000, 1)} \\\\")
lines += [r"\bottomrule", r"\end{tabular}}", r"\end{table}"]
(OUT / "tab_multilayer.tex").write_text(boldhead("\n".join(lines) + "\n"))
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
assert F5 == 5
m("CatFields", "five"); m("CatOursMB", fint(S5 / 1e6)); m("CatOrdMB", fint(F5 * K_field / 1e6))
m("CatCrossFive", fint(round(cross5, -2))); m("CatCrossOne", fint(round(cross1, -2)))
m("CatSavePct", fint(100 * (1 - S5 / (F5 * K_field))))
# one pair under every C4 field (sum of per-field mean certificates) against downloading SST and P90 only
m("CatClaimKB", fint(F5 * P5 / 1000)); m("CatDownBreak", fint(round(dev["download_lz4"] / P5, -1)))
qs = [10 ** (e / 4) for e in range(4, 25)]
cc = lambda S, F, P: " ".join(f"({q:.4g},{(S + F * q * P) / 1e6:.4g})" for q in qs)
cat = rf"""\begin{{tikzpicture}}
\begin{{loglogaxis}}[width=250pt, height=117pt, xlabel={{Queries per field}}, ylabel={{Stored + sent (MB)}},
  legend pos=north west, legend columns=2, legend style={{font=\footnotesize}}, label style={{font=\footnotesize}}, tick label style={{font=\footnotesize}}, grid=major, xmin=10, xmax=1e6, ymax=3e6, legend cell align=left]
\addplot[mark=*, mark repeat=4, very thick, solid, red] coordinates {{{cc(S5, F5, P5)}}};
\addplot[mark=square*, mark repeat=4, very thick, solid, black] coordinates {{{cc(F5 * K_field, F5, R5)}}};
\addplot[mark=o, mark repeat=4, mark options={{solid}}, thick, dashed, red] coordinates {{{cc(S1, 1, P1)}}};
\addplot[mark=square, mark repeat=4, mark options={{solid}}, thick, dashed, black] coordinates {{{cc(K_field, 1, R1)}}};
\legend{{Ours{{,}} {F5} fields, {F5} orderings, Ours{{,}} 1 field, 1 ordering}}
\end{{loglogaxis}}
\end{{tikzpicture}}
"""
(OUT / "fig_catalog.tex").write_text(cat)
m("MultiN", fint(sum(x["n"] for x in c4s) + mc2["fields"]["day_to_day"]["summary"]["n"]))
m("MultiAllOK", "all" if ok_all else "not all"); m("MultiAllOKCap", "All" if ok_all else "Not all")
m("MultiOwnerPct", fmt(100 * c4s[0]["owner_storage_frac"], 0)); m("MultiOwnerS", fmt(c4s[0]["owner_ms"] / 1000, 1))
m("MultiExactLo", fmt(min(x["adhoc_over_exact"] for x in c4s), 2)); m("MultiExactHi", fmt(max(x["adhoc_over_exact"] for x in c4s), 2))
m("MultiKrtLo", fmt(min(x["adhoc_over_krt"] for x in c4s), 1)); m("MultiKrtHi", fmt(max(x["adhoc_over_krt"] for x in c4s), 1))
m("MultiSstPninetyExact", fmt(mc4["fields"]["sst_minus_p90"]["summary"]["adhoc_over_exact"], 2)); m("MultiVerifyPP", fmt(max(x["verify_p95"] for x in c4s), 2))
dd = mc2["fields"]["day_to_day"]["summary"]
m("DayKB", fmt(dd["adhoc_median"] / 1000, 1)); m("DayOverExact", fmt(dd["adhoc_over_exact"], 2)); m("DayOverKrt", fmt(dd["adhoc_over_krt"], 1))
m("DayProvePPS", fmt(dd["prove_p95"] / 1000, 1)); m("DayVerifyPP", fmt(dd["verify_p95"], 2))

# ---------------------------------------------------------------- adversarial grids
wc = json.load(open(D / "worstcase.json"))
fam_names = {"serpentine": "Serpentine channel", "moat": "Ring moat", "noise": "Uniform noise", "masked": "35\\% random voids"}
lines = [r"\begin{table}[t]", r"\centering",
         r"\caption{Adversarial synthetic grids ($n\times n$ cells, $b=3$, block certificates). Values are medians over one query (serpentine), two queries (moat), or five queries (noise and voids). Raster: the size of the committed layers. Peak: the prover's peak resident memory, including the commitment.}",
         r"\label{tab:worst}", r"\small", r"\setlength{\tabcolsep}{3pt}", r"\resizebox{\columnwidth}{!}{%", r"\begin{tabular}{lrrrrrr}", r"\toprule",
         r"Family & $n$ & Cert. & Cert./ & Prove & Verify & Peak \\",
         r" & & (kB) & raster & (ms) & (ms) & (MB) \\", r"\midrule"]
wc_ok = all(d["ok"] for d in wc)
for fam in ("serpentine", "moat", "noise", "masked"):
    for n in sorted({d["n"] for d in wc}):
        q = [d for d in wc if d["family"] == fam and d["n"] == n]
        if not q or n not in (256, 2048):
            continue
        med = lambda k: float(np.median([d[k] for d in q]))
        lines.append(f"{fam_names[fam] if n == 256 else ''} & {n} & {fmt(med('bytes') / 1000, 1)} & {fmt(med('bytes') / (q[0]['raster_mb'] * 1e6), 3)} & {fmt(med('prove_ms'), 0)} & {fmt(med('verify_ms'), 2)} & {fint(max(d['peak_mb'] for d in q) * 1.048576)} \\\\")
lines += [r"\bottomrule", r"\end{tabular}}", r"\end{table}"]
(OUT / "tab_worstcase.tex").write_text(boldhead("\n".join(lines) + "\n"))
sp = {d["n"]: d for d in wc if d["family"] == "serpentine"}
m("WcAllOK", "all" if wc_ok else "not all"); m("WcN", str(len(wc)))
m("WcSerpMB", fmt(sp[2048]["bytes"] / 1e6, 1)); m("WcSerpX", fmt(sp[2048]["bytes"] / (sp[2048]["raster_mb"] * 1e6), 1))
m("WcSerpVerifyMs", fint(sp[2048]["verify_ms"])); m("WcSerpCells", fint(sp[2048]["corridor"]))
mo = [d for d in wc if d["family"] == "moat" and d["n"] == 2048][0]
m("WcMoatKB", fmt(mo["bytes"] / 1000, 0)); m("WcMoatRing", fint(mo["ring"]))
m("WcPeakMB", fint(max(d["peak_mb"] for d in wc) * 1.048576))  # peak_mb holds MiB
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
m("BlN", str(len(rnd))); m("BlCerts", fint(BB[rnd].size)); m("BlFlip", str(int((conn[:, 0] != conn[:, -1]).sum())))
m("BlChange", str(int((conn.min(1) != conn.max(1)).sum())))
m("BlMedKB", fmt(np.median(by[rnd]) / 1000, 1)); m("BlPKB", fmt(np.percentile(by[rnd], 95) / 1000, 1))
m("BlSweepKB", fint(np.median(by[rnd].sum(1)) / 1000)); m("BlOverKrt", fmt(np.median(by[rnd] / kb[rnd]), 1))
m("BlVerifyPP", fmt(np.percentile(vv[rnd], 95), 2)); m("BlProvePP", fint(np.percentile(pp[rnd], 95)))
m("BlDownKB", fint(bs["download_raw"] / 1000)); m("BlDownZKB", fint(bs["download_zlib9"] / 1000))
m("BlKrtCatMB", fmt(17 * bs["fields"]["0"]["krt_storage"] / 1e6, 1)); m("BlHashKB", fint(bs["fields"]["0"]["hash_bytes"] / 1000))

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
    names = {(0, 0): "s", (4, 0): "u", (0, 2): "p", (1, 3): "q"}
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
         r" legend pos=north west, legend style={font=\small}, label style={font=\small}, tick label style={font=\small},"
         r" grid=major, legend cell align=left, title={(c) Certificate bytes, same commitment and $B(s,u)=0$}, title style={font=\small}, xtick={8,32,128,512,1024}, xticklabels={8,32,128,512,1024}]"]
for b in (3, 4, 5):
    lines.append(rf"\addplot[swred, thick, mark={marks[b]}, mark size=1.6pt{'' if b == 3 else ', forget plot'}] coordinates {{{sw_coords('minus_bytes', b)}}};")
for b in (3, 4, 5):
    lines.append(rf"\addplot[swon, thick, dashed, mark={marks[b]}, mark size=1.6pt, mark options={{solid}}{'' if b == 3 else ', forget plot'}] coordinates {{{sw_coords('plus_bytes', b)}}};")
dl = " ".join(f"({int(r['n'])},{r['download_bytes']:.6g})" for r in sw if int(r["b"]) == 3)
lines.append(rf"\addplot[black, thick, dotted] coordinates {{{dl}}};")
lines.append(r"\legend{$D-A$, $D+A$, Both layers}")
lines += [r"\end{loglogaxis}", r"\end{tikzpicture}"]
(OUT / "fig_switch.tex").write_text("\n".join(lines) + "\n")
fo = json.loads((D / "forgeries.txt").read_text().splitlines()[-1])
assert fo["accepted"] == fo["false_accepted"] == fo["other_check"] == 0
m("FoN", fint(fo["forgeries"])); m("FoKinds", str(fo["kinds"]))
sv = re.findall(r"^certificates (\d+)  wrong level accepted: (\d+)  verifiers disagree: (\d+)$", (D / "second_verifier.txt").read_text(), re.M)
assert len(sv) == 4 and all(x[1:] == ("0", "0") for x in sv)
m("SvfN", fint(sum(int(x[0]) for x in sv)))
m("NMalformed", fint(g(r"\[malformed\] (\d+)")))

# ---- added larger-window test (plan in experiments/.../preregistration/larger_window_2015.md) ----
LW = D / "larger_window"
lw = json.load(open(LW / "larger_window.json"))
lwq = {k: json.load(open(LW / f"{k}_queries.json")) for k in lw}
assert all(v["n_verified"] == v["n_level_agrees"] == v["n"] == 50 for v in lw.values())


def lw_faster(k, dl):  # queries whose proving, transfer at 50 Mb/s and verification together beat the download
    return sum((q["prove_ms"] + q["verify_ms"]) / 1e3 + q["bytes"] * 8 / 50e6 < lw[k]["download_s_50mbit"][dl] for q in lwq[k])


lines = [r"\begin{table*}[t]", r"\centering",
         r"\caption{The 2015 heatwave field on nested windows at the same resolution, 50 random pairs each, default ring search. The last row places the pairs of the first window in the largest one. Download: both layers compressed, with the transfer time at 50~Mb/s. Faster: queries for which proving, sending, and verifying the certificate took less time than that transfer.}",
         r"\label{tab:window}", r"\small", r"\setlength{\tabcolsep}{3.5pt}", r"\begin{tabular}{lrrrrrrrrr}", r"\toprule",
         r"& & & \multicolumn{2}{c}{Certificate, kB} & Download/ & Verify & \multicolumn{1}{c}{Prove, s} & & Peak \\", r"\cmidrule(lr){4-5}",
         r"Window & Rings & Download & Median & p95 & ours & p95 (ms) & p50 / p95 & Faster & memory \\", r"\midrule"]
for k in ("A", "B", "C", "D", "D_fixed"):
    v = lw[k]
    name = "Same, first window's pairs" if k == "D_fixed" else f"${v['rows']}\\times{v['cols']}$ ({fmt(v['cells'] / 1e6, 1) if v['cells'] < 1e8 else fint(v['cells'] / 1e6)}\\,M)"
    mb = v["download"]["lz4"] / 1e6
    lines.append(f"{name} & {fint(100 * v['ring_share'])}\\% & {fmt(mb, 1) if mb < 100 else fint(mb)} MB, {fmt(v['download_s_50mbit']['lz4'], 1)} s & "
                 f"{fmt(v['bytes_p50'] / 1e3, 1)} [{fmt(v['bytes_p50_ci'][0] / 1e3, 1)}, {fmt(v['bytes_p50_ci'][1] / 1e3, 1)}] & {fmt(v['bytes_p95'] / 1e3, 1)} & "
                 f"{fint(v['lz4_over_cert'])} & {fmt(v['verify_ms_p95'], 2)} & {fmt(v['prove_ms_p50'] / 1e3, 1)} / {fmt(v['prove_ms_p95'] / 1e3, 1)} & {lw_faster(k, 'lz4')}/50 & {fmt(v['peak_bytes'] / 1e9, 1)} GB \\\\")
lines += [r"\bottomrule", r"\end{tabular}", r"\end{table*}"]
(OUT / "tab_window.tex").write_text(boldhead("\n".join(lines) + "\n"))
wa, wd, wf = lw["A"], lw["D"], lw["D_fixed"]
m("WinCells", fint(wd["cells"] / 1e6)); m("WinCellX", fint(wd["cells"] / wa["cells"]))
m("WinDownMB", fint(wd["download"]["lz4"] / 1e6)); m("WinDownS", fint(wd["download_s_50mbit"]["lz4"])); m("WinDownX", fint(wd["download"]["lz4"] / wa["download"]["lz4"]))
m("WinZstdMB", fint(wd["download"]["zstd9_bitshuffle"] / 1e6)); m("WinZstdOver", fint(wd["best_over_cert"])); m("WinZstdFaster", str(lw_faster("D", "zstd9_bitshuffle")))
m("WinCertKB", fmt(wd["bytes_p50"] / 1e3, 1)); m("WinCertX", fmt(wd["bytes_p50"] / wa["bytes_p50"], 1)); m("WinMaxKB", fint(wd["bytes_max"] / 1e3))
m("WinOver", fint(wd["lz4_over_cert"])); m("WinFaster", str(lw_faster("D", "lz4")))
m("WinProveP", fint(wd["prove_ms_p50"] / 1e3)); m("WinProvePP", fint(wd["prove_ms_p95"] / 1e3)); m("WinVerifyPP", fmt(wd["verify_ms_p95"], 1))
m("WinTotal", str(sum(v["n"] for v in lw.values()))); m("WinOwnerS", fmt(wd["owner_ms"] / 1e3, 1))
pairs_ad = list(zip(lwq["A"], lwq["D_fixed"]))
assert all(x["B"] == y["B"] for x, y in pairs_ad)
m("WinFixedX", fmt(np.median([y["bytes"] / x["bytes"] for x, y in pairs_ad]), 2))
pr = [json.loads(l) for l in open(LW / "D_pathroots_cert.jsonl")][1:]
assert len(pr) == 50 and all(y["ok"] and y["B"] == x["B"] and y["ring"] == x["ring"] for x, y in zip(lwq["D"], pr))
m("WinPathP", fint(np.median([y["prove_ms"] for y in pr]) / 1e3)); m("WinPathPP", fint(np.percentile([y["prove_ms"] for y in pr], 95) / 1e3))
m("WinPathFaster", str(sum((y["prove_ms"] + y["verify_ms"]) / 1e3 + y["bytes"] * 8 / 50e6 < wd["download_s_50mbit"]["lz4"] for y in pr)))
m("WinPathZstdFaster", str(sum((y["prove_ms"] + y["verify_ms"]) / 1e3 + y["bytes"] * 8 / 50e6 < wd["download_s_50mbit"]["zstd9_bitshuffle"] for y in pr)))
# median over the queries of the line rate (Mb/s) at which certificate and download would take equally long
m("WinPathEven", fint(round(np.median([(wd["download"]["lz4"] - y["bytes"]) * 8e-3 / (y["prove_ms"] + y["verify_ms"]) for y in pr]), -1)))

# ---- added test of a published claim (plan in experiments/.../preregistration/published_claim_2014.md) ----
PC = D / "published_claim"
pcj = json.load(open(PC / "published_claim.json"))
pcq = [{k: v if k in ("day", "field", "witness") else float(v) if v else None for k, v in r.items()} for r in _csv.DictReader(open(PC / "queries.csv"))]
pcd = list(_csv.DictReader(open(PC / "days.csv")))
cmain, cpair = [r for r in pcq if r["main"]], [r for r in pcq if not r["main"]]
cf = {k: [r for r in cmain if r["field"] == k] for k in ("A", "H1", "H2", "H3", "H4", "T")}  # the paper writes E_1 to E_4 for H1 to H4
assert len(pcd) == 153 and all(len(v) == 153 for v in cf.values()) and len(cpair) == 27 * 153
cl_wide = lambda r: r["field"] == "T" or (r["day"], r["field"]) == ("20140601", "H4")  # values beyond the 16-bit input of the ordering program (note 4 of the plan)
assert all(r["verified"] and r["labeling"] and r["ordering"] == (None if cl_wide(r) else 1) for r in pcq) and all(r["separate_verifier"] for r in cmain)


def cl_arrival(rows):  # decision rule: the first run of at least five joined days that starts inside the test period
    j = [r["B"] >= 1 for r in rows]
    return next((k for k in range(1, len(rows) - 4) if not j[k - 1] and all(j[k:k + 5])), None)


def cl_date(day):
    return f"{int(day[6:])}~{'January February March April May June July August September October November December'.split()[int(day[4:6]) - 1]}"


cl_in = lambda day: "20140911" <= day <= "20140917"  # within three days of 14 September
chone, k0 = cf["H1"], cl_arrival(cf["H1"])
assert chone[k0]["day"] == pcj["rule"]["arrival"] and pcj["rule"]["supported"] == cl_in(chone[k0]["day"]) == False
ku = max(k for k, r in enumerate(chone) if r["f_u"] < 1) + 1  # the shelf cell stays above the threshold from this day to the end
cl_warm = [int(r["day"]) for r in chone[:ku] if r["f_u"] >= 1]  # earlier days on which the shelf cell was above the threshold
assert cl_warm == list(range(cl_warm[0], cl_warm[-1] + 1))  # one run of days within one month
cl_gap = chone[ku:k0]  # both cells above the threshold, and cooler water between them
assert cl_gap and all(r["witness"] == "ring" and min(r["f_s"], r["f_u"]) >= 1 > r["B"] for r in cl_gap)
cl_pre, cl_post = [r for r in chone if r["day"] < "20140914"], [r for r in chone if r["day"] >= "20140914"]
assert not any(r["B"] >= 1 for r in cl_pre) and not any(r["B"] >= 1 for k in ("H2", "H3", "H4") for r in cf[k])
cl_dip = [fmt(-r["B"] / 1000, 2) for r in cl_gap]
cl_sets = {}
for r in cpair:
    cl_sets.setdefault((r["s_row"], r["s_col"], r["u_row"], r["u_col"]), []).append(r)
assert all(v[cl_arrival(v)]["day"] == chone[k0]["day"] for v in cl_sets.values())  # every pair starts on the same day
cl_up = [cl_arrival([dict(r, B=r["B"] - x) for r in v]) for v in cl_sets.values() for x in (100, 200, 300, 400)]
assert min(chone[k]["day"] for k in cl_up if k is not None) == "20140927"  # with a higher threshold, no pair has a run before 27 September
cl_arr2 = lambda rows, cut: next((r["day"] for k, r in enumerate(rows) if 0 < k < len(rows) - 4 and not cut(rows[k - 1]) and all(map(cut, rows[k:k + 5]))), None)
cl_both = lambda r: min(r["f_s"], r["f_u"]) >= 1  # both cells above the threshold, whatever lies between them (computed afterwards)
cl_end = {k: cl_arr2(v, cl_both) for k, v in cl_sets.items()}
assert len(cl_end) == 27 and all(cl_in(d) for d in cl_end.values())  # the two cells alone would support the published date for every pair
cl_low, cl_run = -max(r["B"] for r in chone[:k0]), min(r["B"] for r in chone[k0:k0 + 5])  # room before a day before the run is joined, and before the run breaks
assert cl_low >= cl_run > 1  # changes of at most cl_run - 1 stored units keep the date, and of at most cl_low keep it outside the margin
cl_down = {n: sum(int(r[f"lz4_{k}"]) for r in pcd for k in n) for n in (("sst", "p90"), ("sst", "p90", "mean", "sd"))}
cl_b, cl_pr, cl_ve = (np.array([r[k] for r in cmain]) for k in ("bytes", "prove_ms", "verify_ms"))
m("ClDays", str(len(pcd))); m("ClCerts", fint(len(cmain))); m("ClPairCerts", fint(len(cpair))); m("ClPairs", str(len(cl_sets)))
m("ClArrival", cl_date(chone[k0]["day"])); m("ClShelf", cl_date(chone[ku]["day"])); m("ClShelfEarly", f"{cl_warm[0] % 100}--{cl_date(str(cl_warm[-1]))}"); m("ClGapEnd", cl_date(cl_gap[-1]["day"])); m("ClGapDays", str(len(cl_gap)))
m("ClDips", ", ".join(cl_dip[:-1]) + ", and " + cl_dip[-1]); m("ClTrackArrival", cl_date(cf["T"][cl_arrival(cf["T"])]["day"]))
m("ClBothDate", cl_date(cl_arr2(chone, cl_both))); m("ClBothDays", str(sum(map(cl_both, chone)))); m("ClBothCut", str(sum(cl_both(r) and r["B"] < 1 for r in chone)))
cl_ep = json.load(open(PC / "endpoint_bounds.json"))["days"]  # lower bounds at the two cells that a certificate alone proves (tools/endpoint_bounds.py)
assert sorted(cl_ep) == [r["day"] for r in chone] and all(e["level"] == r["B"] and e["bytes"] == r["bytes"] and r["B"] <= e["offshore"] <= r["f_s"] and r["B"] <= e["shelf"] <= r["f_u"] for r in chone for e in [cl_ep[r["day"]]])
cl_ex = [e | dict(day=d) for d, e in sorted(cl_ep.items()) if e["level"] < 1 <= min(e["offshore"], e["shelf"])]
m("ClExProven", ("Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine")[len(cl_ex)]); m("ClExOf", {9: "nine"}[sum(cl_both(r) and r["B"] < 1 for r in chone)]); m("ClExDay", cl_date(cl_ex[0]["day"])); m("ClExKB", fint(cl_ex[0]["bytes"] / 1e3))
m("ClExWarm", fmt(min(cl_ex[0]["offshore"], cl_ex[0]["shelf"]) / 1000, 3)); m("ClExDrop", fmt(-cl_ex[0]["level"] / 1000, 3))
m("ClKeepDate", fmt((cl_run - 1) / 1000, 3)); m("ClKeepOut", fmt(cl_low / 1000, 3))
m("ClPreDays", str(len(cl_pre))); m("ClPostDays", str(len(cl_post))); m("ClPostJoined", str(sum(r["B"] >= 1 for r in cl_post)))
m("ClMeanPreJoined", str(sum(r["B"] >= 1 for r in cf["A"][:len(cl_pre)])))
m("ClMedKB", fmt(np.median(cl_b) / 1e3, 1)); m("ClMaxKB", fint(cl_b.max() / 1e3)); m("ClTotalMB", fint(cl_b.sum() / 1e6))
m("ClHoneMB", fmt(sum(r["bytes"] for r in chone) / 1e6, 1)); m("ClDownTwoGB", fmt(min(cl_down.values()) / 1e9, 1)); m("ClDownGB", fmt(max(cl_down.values()) / 1e9, 1))
m("ClProveP", fmt(np.median(cl_pr) / 1e3, 1)); m("ClProvePP", fmt(np.percentile(cl_pr, 95) / 1e3, 1)); m("ClVerifyMax", fmt(cl_ve.max(), 1))

cl_sep = [r for r in chone if r["day"] >= "20140901"]  # the figure shows September and October, x = days since 1 September
cl_line = lambda key: " ".join(f"({x},{r[key] / 1000:.3f})" for x, r in enumerate(cl_sep))
claim = rf"""\begin{{tikzpicture}}
\begin{{axis}}[width=248pt, height=118pt, xmin=0, xmax=60, xtick={{0,14,30,44,60}}, xticklabels={{1 Sept.,15 Sept.,1 Oct.,15 Oct.,31 Oct.}}, ymin=-2.4, ymax=3.4,
  ylabel={{$^\circ$C above threshold}}, label style={{font=\footnotesize}}, tick label style={{font=\footnotesize}}, grid=major]
\addplot[gray, thick, dashed] coordinates {{{cl_line("f_s")}}};
\addplot[gray, very thick] coordinates {{{cl_line("f_u")}}};
\addplot[black, very thick] coordinates {{{cl_line("B")}}};
\addplot[black, thin] coordinates {{(0,0) (60,0)}};
\draw[red, thick, dashed] ({{axis cs:13,0}} |- {{axis description cs:0,0}}) -- ({{axis cs:13,0}} |- {{axis description cs:0,1}});
\node[font=\footnotesize, anchor=south west, inner sep=1pt, fill=white] at (axis cs:1,2) {{Offshore}};
\node[font=\footnotesize, anchor=south west, inner sep=1pt, fill=white] at (axis cs:37.5,2.2) {{Shelf}};
\node[font=\footnotesize, anchor=north, inner sep=1pt, fill=white] at (axis cs:29,-0.8) {{Critical level}};
\end{{axis}}
\end{{tikzpicture}}
"""
(OUT / "fig_claim.tex").write_text(claim)

# ---- added tests on design choices and on the robustness of the Oregon test (plan: preregistration/design_tests_2026.md) ----
DT = D / "design_tests"
dt, sh, oi, ws = (json.load(open(DT / f"{k}.json")) for k in ("design_tests", "threshold_shift", "oisst", "wrong_servers"))
wm = json.load(open(D / "wider_map" / "summary.json"))  # post hoc: the days that decide the date on a larger map
assert wm["levels"] == wm["levels_unchanged"] == wm["enclosed"] == wm["oisst"]["enclosed"] == 84 and wm["arrivals"] == ["20140918"]
assert wm["max_level"] < 1 and wm["oisst"]["max_level"] < 1 and all(wm["oisst"]["main_unchanged"])
m("WmTimes", {4: "four"}[round(wm["times_larger"])])
tr, lc, od, ou, pc_ = dt["trees"], dt["layer_count"], dt["ordering"], dt["ours"], dt["proving_the_check"]
assert all(v["all_ok"] and v["flips"][2] == 0 for v in tr.values())  # every certificate verified, no flipped one gave a wrong level
t2 = tr["dev200"]
x3 = lambda v, nd=2: (fmt(v[0], nd), fmt(v[1], nd), fmt(v[2], nd))
m("TrX", x3(t2["split_over_joint"])[0]); m("TrLo", x3(t2["split_over_joint"])[1]); m("TrHi", x3(t2["split_over_joint"])[2])
assert t2["split_smaller"] == 0 and t2["n"] == 200
m("TrVerX", fmt(t2["split_verify_ms_p50"] / t2["joint_verify_ms_p50"], 1))
two4 = [tr["c4_sst_minus_p90"], tr["c4_sst_minus_p50"]]  # two of the four committed layers used
m("TrTwoLo", fmt(min(v["split_over_joint"][0] for v in two4), 2)); m("TrTwoHi", fmt(max(v["split_over_joint"][0] for v in two4), 2))
m("TrTwoSmaller", str(sum(v["split_smaller"] for v in two4))); m("TrTwoN", str(sum(v["n"] for v in two4)))
m("TrFour", fmt(tr["c4_offshore_two_climatologies"]["split_over_joint"][0], 2))
m("TrFlips", fint(sum(sum(v["flips"]) for v in tr.values()))); m("TrCerts", fint(sum(v["n"] for v in tr.values())))
m("LcX", fmt(lc["four_over_two"][0], 2)); m("LcLo", fmt(lc["four_over_two"][1], 2)); m("LcHi", fmt(lc["four_over_two"][2], 2))
m("LcTwoExact", fmt(lc["two_over_exact"][0], 2)); m("LcFourExact", fmt(lc["four_over_exact"][0], 2))
obest = min((k for k in od if od[k]["break_even"]), key=lambda k: od[k]["break_even"])
m("OrdBestQ", obest); m("OrdBestX", fmt(od[obest]["storage_over_field"], 1)); m("OrdBestKB", fmt(od[obest]["median"] / 1e3, 1))
m("OrdBestOver", fmt(od[obest]["ours_over"][0], 1)); m("OrdBestEven", fint(round(od[obest]["break_even"], -2)))
m("OrdMinX", fmt(min(v["storage_over_field"] for v in od.values()), 1)); m("OrdFourEven", fint(round(od["4"]["break_even"], -2)))
assert [k for k in od if od[k]["break_even"] is None] == ["10"] and od["10"]["ours_over"][2] < 1
m("ChkComp", fint(pc_["compressions"][0])); m("ChkPer", fint(round(pc_["constraints_per_compression"], -2)))
m("ChkM", fint(pc_["median_constraints"] / 1e6)); m("ChkS", fint(pc_["median_prove_s"]))
rowsd = []
ra = 1799 * 3600 * 2
for b_ in ("3", "4", "5"):
    v = ou[b_]
    rowsd.append(f"Ours, $b={b_}$ & {fmt(v['storage'] / 1e6, 1)} & {fmt(v['storage'] / ra, 2)} & {fmt(v['median'] / 1e3, 1)} & {fmt(v['p95'] / 1e3, 1)} & --- \\\\")
sp = [json.loads(l) for l in open(DT / "trees_dev200.jsonl")]
spb = [r["split"] for r in sp[1:]]
rowsd.append(f"One tree per layer, $b=3$ & {fmt(sp[0]['split_hash_bytes'] / 1e6, 1)} & {fmt(sp[0]['split_hash_bytes'] / ra, 2)} & {fmt(np.median(spb) / 1e3, 1)} & {fmt(np.percentile(spb, 95) / 1e3, 1)} & --- \\\\")
rowsd.append(r"\midrule")
for q_ in ("4", "5", "6", "7", "8", "9", "10"):
    v = od[q_]
    rowsd.append(f"Ordering, $2^{{{q_}}}$ entries & {fmt(v['storage'] / 1e6, 1)} & {fmt(v['storage_over_field'], 2)} & {fmt(v['median'] / 1e3, 1)} & {fmt(v['p95'] / 1e3, 1)} & "
                 f"{fint(round(v['break_even'], -2)) if v['break_even'] else 'never'} \\\\")
(OUT / "tab_design.tex").write_text(boldhead("\n".join([
    r"\begin{table}[t]", r"\centering",
    r"\caption{Storage against proof size on the 200 development queries ($\mathrm{SST}-P_{90}$, two committed layers). Index: bytes kept besides the raw layers, also as a multiple of one 16-bit layer. Ours serves every field, an ordering only one. Repaid: queries after which an ordering's smaller proofs repay its index (against $b=3$).}",
    r"\label{tab:design}", r"\small", r"\setlength{\tabcolsep}{3pt}", r"\resizebox{\columnwidth}{!}{%", r"\begin{tabular}{lrrrrr}", r"\toprule",
    r"& \multicolumn{2}{c}{Index} & \multicolumn{2}{c}{Proof, kB} & Repaid \\", r"\cmidrule(lr){2-3}\cmidrule(lr){4-5}",
    r"Design & MB & $\times$ layer & Median & p95 & (queries) \\", r"\midrule", *rowsd, r"\bottomrule", r"\end{tabular}}", r"\end{table}"]) + "\n"))

# the Oregon test under shifted thresholds, on a second product, and as answered by wrong servers
sm = {r["shift"]: r for r in sh["main"]}
so = {r["shift"]: r for r in oi["main"]}
day_ = lambda x: int(x[6:]) if x and x[:6] == "201409" else None
assert sm[0.0]["arrival"] == chone[k0]["day"] == so[0.0]["arrival"] and list(oi["pair_arrivals"]["0.0"]) == [so[0.0]["arrival"]] and not oi["moved"]
assert [day_(sm[-k / 10]["arrival"]) for k in (1, 2, 3, 4)] == [17, 16, 15, 14] and all(sm[k / 10]["arrival"] is None for k in (1, 2, 3, 4))
assert [day_(so[k / 10]["arrival"]) for k in (-4, -3, -2, -1, 0, 1)] == [15, 15, 15, 17, 18, 18] and all(so[k / 10]["arrival"] is None for k in (2, 3, 4))
assert all(sm[k]["supported"] == so[k]["supported"] == (k < 0) for k in sm)
osh = [r for r in oi["days"]]
m("OiShelf", cl_date(osh[max(k for k, r in enumerate(osh) if r["f_u"] < 1) + 1]["day"])); m("OiFiles", fint(oi["files"]))
sv = ws["servers"]
co = [v for k, v in sv.items() if k.startswith(("mean", "every")) and k != "mean_for_p90"]
assert len(co) == 10 and all(v["arrival"] == ws["true_arrival"] == chone[k0]["day"] for v in [*co, sv["full8"]]) and not sv["full8"]["wrong_days"]
assert min(len(v["wrong_days"]) for v in co) == 0
m("SvCoarseMax", str(max(len(v["wrong_days"]) for v in co))); m("SvMean", cl_date(sv["mean_for_p90"]["arrival"])); m("SvMeanDays", str(len(sv["mean_for_p90"]["wrong_days"])))

# full query statement in general-purpose proof systems (zk_comparison/, summary by analyse.py), post hoc
zk = json.load(open(D / "zk_comparison" / "summary.json"))


def zk_med(run, key):
    v = zk[run][key]
    return v["median"] if isinstance(v, dict) else v


def zk_time(ms):
    return f"{fmt(ms / 1e3, 1) if ms < 1e5 else fint(ms / 1e3)} s" if ms >= 1e3 else f"{fmt(ms, 0 if ms >= 10 else 1 if ms >= 1 else 2)} ms"


def zk_mem(mb):
    return f"{fmt(mb / 1e3, 1)} GB" if mb >= 1e3 else f"{fint(mb)} MB"


def zk_row(name, run):
    v = zk[run]
    verify = zk_med(run, "verify_ms")
    peak = zk_mem(v["process_peak_mb"]) if v["process_peak_mb"] > 20 else "$<$14 MB"
    owner = v["commit_ms"] if "commit_ms" in v else v["setup_ms"] + v["compile_ms"]
    return (f"{name} & {zk_time(zk_med(run, 'prove_ms'))} & {fmt(verify, 2 if verify < 1 else 1)} & {fmt(zk_med(run, 'bytes') / 1e3, 1)} & "
            f"{peak} & {zk_time(owner)} \\\\")


zk_sides = [16, 32, 64, 128, 256, 512, 1024, "full"]
zk_other = [f"{d}_{n}" for d in ("fast", "small", "key", "hash") for n in zk_sides if f"{d}_{n}" in zk]
assert all(zk[r][k]["to_ours"]["ours_better"] == 30 for r in zk_other for k in ("prove_ms", "verify_ms"))
assert all(zk[r]["bytes"]["to_ours"]["ours_better"] == (0 if r.startswith(("key", "hash")) else 30) for r in zk_other)
zf, zx = zk["fast_full"], zk["key_full_extrapolated"]
zk_own = [zk[r]["setup_ms"] + zk[r]["compile_ms"] for r in ("key_256", "key_512")]
zk_own_full = (zk_own[1] + (zk_own[1] - zk_own[0]) / (512**2 - 256**2) * (1799 * 3600 - 512**2)) / 1e3
su = {}
for k in ("dev200_t1", "dev200_t4", "stations_t1", "stations_t4"):
    r = [json.loads(l) for l in open(D / "succinct" / f"{k}.jsonl")]
    su[k] = dict(head=r[0], setups=[x for x in r if x.get("setup")], q=[x for x in r if "B" in x])
    fit = [x for x in su[k]["q"] if "error" not in x]
    assert all(x["ok"] and not x["wrong_accepted"] and x["bytes"] == 196 for x in fit)
    su[k]["fit"] = fit
su_native = {"dev200": [json.loads(l) for l in open(D / "heatwave_dev200_adhoc.jsonl")][1:], "stations": [json.loads(l) for l in open(D / "station_queries" / "S_block.jsonl")][1:]}


def su_stats(k):
    nat = su_native[k.split("_")[0]]
    f = su[k]["fit"]
    assert all(nat[x["i"] - 1]["B"] == x["B"] and nat[x["i"] - 1]["s"] == x["s"] and nat[x["i"] - 1]["u"] == x["u"] for x in f)
    wrap, total = np.array([x["prove_ms"] for x in f]), np.array([x["prove_ms"] + nat[x["i"] - 1]["prove_ms"] for x in f])
    ver = np.array([x["verify_ms"] for x in f])
    return dict(wrap=np.percentile(wrap, [50, 95]) / 1e3, total=np.percentile(total, [50, 95]) / 1e3, verify=np.percentile(ver, [50, 95]),
                n=len(su[k]["q"]), fit=len(f), peak=max(x["peak_mb"] for x in f), nat=np.median([nat[x["i"] - 1]["bytes"] for x in f]),
                total_ci=[v / 1e3 for v in boot_ci(total)])


s1, s4, b1, b4 = (su_stats(k) for k in ("dev200_t1", "dev200_t4", "stations_t1", "stations_t4"))
m("SuBytes", "196"); m("SuTotalP", fmt(s1["total"][0], 1)); m("SuTotalPP", fmt(s1["total"][1], 1)); m("SuTotalLo", fmt(s1["total_ci"][0], 1)); m("SuTotalHi", fmt(s1["total_ci"][1], 1))
m("SuWrapP", fmt(s1["wrap"][0], 1)); m("SuFourP", fmt(s4["total"][0], 1)); m("SuFourPP", fmt(s4["total"][1], 1)); m("SuVerify", fmt(s1["verify"][0], 1))
m("SuPeakGB", fmt(max(s1["peak"], s4["peak"]) / 1e3, 1)); m("SuStTotalP", fmt(b1["total"][0], 1)); m("SuStTotalPP", fmt(b1["total"][1], 1)); m("SuStFourP", fmt(b4["total"][0], 1)); m("SuStFit", str(b1["fit"])); m("SuStMiss", str(b1["n"] - b1["fit"]))
none = {k: sum("not covered" in x.get("error", "") for x in su[k]["q"]) for k in su}
assert s1["fit"] == s4["fit"] == 200 - none["dev200_t1"] and b1["fit"] == b4["fit"] and none["stations_t1"] == none["stations_t4"]
m("SuDevFit", str(s1["fit"])); m("SuDevNone", str(none["dev200_t1"])); m("SuStNone", str(none["stations_t1"])); m("SuStBig", str(b1["n"] - b1["fit"] - none["stations_t1"]))
su_set = su["dev200_t1"]["setups"]
m("SuConLo", fint(su_set[0]["constraints"] / 1e3)); m("SuConHi", fint(su_set[-1]["constraints"] / 1e3))
m("SuKeyLo", fint(su_set[0]["pk_bytes"] / 1e6)); m("SuKeyHi", fint(su_set[-1]["pk_bytes"] / 1e6)); m("SuVkB", fint(su_set[0]["vk_bytes"]))
m("SuSetupS", fint(sum(x["setup_ms"] + x["compile_ms"] for x in su_set) / 1e3)); m("SuOwnerS", fint(su["dev200_t1"]["head"]["owner_ms"] / 1e3)); m("SuDigests", fint(su["dev200_t1"]["head"]["digests"]))
m("SuOverKrt", fint(np.median([json.loads(l)["bytes"] for l in list(open(D / "heatwave_dev200_krt.jsonl"))[1:]]) / 196))
m("SuFullX", fint(round(zx["prove_s"] / s4["total"][0], -1)))
lines = [r"\begin{table}[t]", r"\centering",
         r"\caption{Against general-purpose proof systems on the full $1799\times3600$ grid (medians). Whole statement: 30 queries, proof systems on four cores, ours on one. Certificate in Groth16: the \SuDevFit{} of \BigN{} queries that the circuits cover, with the search for the certificate included. Owner: one-time work per raster. The setup of the last two rows serves every raster of this size.}",
         r"\label{tab:zk}", r"\footnotesize", r"\setlength{\tabcolsep}{2.5pt}", r"\begin{tabular}{lrrrrr}", r"\toprule",
         r" &  & {\bfseries Verify} & {\bfseries Proof} &  &  \\",
         r"{\bfseries Method} & {\bfseries Prove} & {\bfseries (ms)} & {\bfseries (kB)} & {\bfseries Memory} & {\bfseries Owner} \\", r"\midrule",
         zk_row("Certificate (ours)", "ours_full"), r"\midrule", r"\multicolumn{6}{l}{\emph{Whole statement}} \\",
         zk_row("STARK, fast", "fast_full"),
         f"Groth16 (extrapolated) & {fint(zx['prove_s'])} s & {fmt(zk_med('key_512', 'verify_ms'), 1)} & {fmt(zk_med('key_512', 'bytes') / 1e3, 1)} & "
         f"{fint(zx['prover_peak_gb'])} GB & {fint(zk_own_full)} s \\\\", r"\midrule", r"\multicolumn{6}{l}{\emph{Certificate inside Groth16 (ours)}} \\"]
for name, k, v in (("One core", "dev200_t1", s1), ("Four cores", "dev200_t4", s4)):
    lines.append(f"{name} & {fmt(v['total'][0], 1)} s & {fmt(v['verify'][0], 1)} & 0.2 & {fmt(v['peak'] / 1e3, 1)} GB & {fmt(su[k]['head']['owner_ms'] / 1e3, 0)} s \\\\")
lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
(OUT / "tab_zk.tex").write_text("\n".join(lines) + "\n")
for tag, key, nd in (("Prove", "prove_ms", 0), ("Verify", "verify_ms", 0), ("Bytes", "bytes", 0)):
    r = zf[key]["to_ours"]
    m(f"Zk{tag}X", fmt(r["median"], nd)); m(f"Zk{tag}Lo", fmt(r["ci"][0], nd)); m(f"Zk{tag}Hi", fmt(r["ci"][1], nd))
m("ZkStarkS", fmt(zf["prove_ms"]["median"] / 1e3, 1)); m("ZkStarkKB", fint(zf["bytes"]["median"] / 1e3)); m("ZkStarkGB", fmt(zf["process_peak_mb"] / 1e3, 1))
m("ZkMinX", fmt(min(zk[r]["prove_ms"]["to_ours"]["median"] for r in zk_other), 0))
m("ZkGrothB", fint(zk_med("key_256", "bytes"))); m("ZkGrothX", fint(zk_med("ours_full", "bytes") / zk_med("key_256", "bytes")))
m("ZkGrothS", fmt(zk_med("key_256", "prove_ms") / 1e3, 1)); m("ZkGrothFullS", fint(zx["prove_s"]))
m("ZkBitsLo", fint(min(zk[r]["conjectured_bits"] for r in zk_other if "conjectured_bits" in zk[r])))
m("ZkBitsHi", fint(max(zk[r]["conjectured_bits"] for r in zk_other if "conjectured_bits" in zk[r])))
m("ZkSmallKB", fint(zk["small_1024"]["bytes"]["median"] / 1e3))
m("ZkFastKB", fint(zk["fast_1024"]["bytes"]["median"] / 1e3))
m("ZkBitsProven", fint(min(zk[r]["proven_bits"] for r in zk_other if "proven_bits" in zk[r])))

# supplement: small-grid comparison, succinct runs
lines = [r"\begin{table}[t]", r"\centering", r"\caption{Whole statement on the $256\times256$ window (65{,}536 cells), medians of 30 queries. Columns as in Table~\ref{tab:zk}.}",
         r"\label{tab:zksmall}", r"\footnotesize", r"\setlength{\tabcolsep}{2.5pt}", r"\begin{tabular}{lrrrrr}", r"\toprule",
         r" &  & {\bfseries Verify} & {\bfseries Proof} &  &  \\",
         r"{\bfseries Method} & {\bfseries Prove} & {\bfseries (ms)} & {\bfseries (kB)} & {\bfseries Memory} & {\bfseries Owner} \\", r"\midrule",
         zk_row("Ours", "ours_256"), zk_row("STARK, fast", "fast_256"), zk_row("STARK, small", "small_256"),
         zk_row("Groth16, raster in keys", "key_256"), zk_row("Groth16, raster hashed", "hash_256"), r"\bottomrule", r"\end{tabular}", r"\end{table}"]
(OUT / "tab_zksmall.tex").write_text("\n".join(lines) + "\n")
lines = [r"\begin{table}[t]", r"\centering", r"\caption{A certificate inside Groth16. Wrap: from the certificate to the proof. Total adds the search for the certificate. Medians and 95th percentiles in seconds. Circuits: slots for nodes, corridor blocks, and ring blocks.}",
         r"\label{tab:wrap}", r"\footnotesize", r"\setlength{\tabcolsep}{3pt}", r"\begin{tabular}{lrrrr}", r"\toprule",
         r"{\bfseries Queries} & {\bfseries Fit} & {\bfseries Wrap} & {\bfseries Total} & {\bfseries Verify (ms)} \\", r"\midrule"]
for name, v in (("Random, one core", s1), ("Random, four cores", s4), ("Buoys, one core", b1), ("Buoys, four cores", b4)):
    lines.append(f"{name} & {v['fit']}/{v['n']} & {fmt(v['wrap'][0], 1)} / {fmt(v['wrap'][1], 1)} & {fmt(v['total'][0], 1)} / {fmt(v['total'][1], 1)} & {fmt(v['verify'][0], 1)} \\\\")
lines += [r"\midrule", r"{\bfseries Circuit} & {\bfseries Used} & {\bfseries Constraints} & {\bfseries Key (MB)} & {\bfseries Setup (s)} \\", r"\midrule"]
for x in su_set:
    used = sum(q["constraints"] == x["constraints"] for q in su["dev200_t1"]["fit"])
    lines.append(f"{x['nodes']}, {x['corridor']}, {x['ring']} & {used}/{s1['fit']} & {fint(x['constraints'])} & {fmt(x['pk_bytes'] / 1e6, 0)} & {fmt((x['setup_ms'] + x['compile_ms']) / 1e3, 0)} \\\\")
lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
(OUT / "tab_wrap.tex").write_text("\n".join(lines) + "\n")

# ---- added test: questions between monitoring buoys (plan: preregistration/station_queries_2026.md) ----
sq = json.load(open(D / "station_queries" / "station_queries.json"))
st, lg, ra_, rd_ = sq["S"], sq["L"], sq["random_A"], sq["random_D"]
assert st["n"] == st["n_ok"] == st["n_agree"] == st["krt_agree"] == st["path_same"] and lg["n"] == lg["n_ok"] == lg["n_agree"] == 200
m("StN", str(st["n"])); m("StOff", str(st["offshore"])); m("StCoast", str(st["coastal"])); m("LgN", str(lg["n"])); groups = [x["group"] for x in json.load(open(D / "station_queries" / "stations.json"))["stations"]]
m("LgOff", str(groups.count("offshore"))); m("LgCoast", str(groups.count("coastal")))
for t, v in (("St", st), ("Lg", lg)):
    m(t + "KB", fmt(v["bytes_p50"] / 1e3, 1)); m(t + "KBLo", fmt(v["bytes_ci"][0] / 1e3, 1)); m(t + "KBHi", fmt(v["bytes_ci"][1] / 1e3, 1)); m(t + "KBPP", fmt(v["bytes_p95"] / 1e3, 1))
    m(t + "MaxKB", fint(v["bytes_max"] / 1e3)); m(t + "RingPct", fint(100 * v["ring_share"])); m(t + "ProveP", fmt(v["prove_p50"] / 1e3, 1)); m(t + "ProvePP", fmt(v["prove_p95"] / 1e3, 1))
    m(t + "VerifyPP", fmt(v["verify_p95"], 2)); m(t + "VerifyMax", fmt(v["verify_max"], 1)); m(t + "Down", fint(v["down_over"])); m(t + "Faster", str(v["faster"])); m(t + "SumMB", fmt(v["bytes_sum"] / 1e6, 1))
    m(t + "Joined", str(v["classes"][0])); m(t + "Cold", str(v["classes"][1])); m(t + "Cut", str(v["classes"][2]))
m("StOverKrt", fmt(st["over_krt"], 1)); m("StOverKrtLo", fmt(st["over_krt_ci"][0], 1)); m("StOverKrtHi", fmt(st["over_krt_ci"][1], 1)); m("StTile", fmt(st["tile_over"], 2)); m("StTileLarger", str(st["tile_larger"]))
m("StOneKB", fint(st["one_offshore_bytes"][1] / 1e3)); m("StPathPP", fmt(st["path_prove_p95"] / 1e3, 1))
m("RaJoined", str(ra_["classes"][0])); m("RdJoined", str(rd_["classes"][0])); m("RdN", str(rd_["n"]))
m("StOneMB", fmt(st["one_offshore_bytes"][1] / 1e6, 1)); m("StCutKB", fmt(st["class_bytes"][2] / 1e3, 1)); m("StProveMax", fmt(st["prove_max"] / 1e3, 1)); m("StTileLo", fmt(st["tile_over_ci"][0], 2)); m("StTileHi", fmt(st["tile_over_ci"][1], 2))
m("StDownMB", fmt(st["download"] / 1e6, 1)); m("LgDownX", fint(lg["down_over"])); m("LgProvePS", fint(lg["prove_p50"] / 1e3)); m("LgProvePPS", fint(lg["prove_p95"] / 1e3)); m("LgSumMB", fmt(lg["bytes_sum"] / 1e6, 1))
ba = json.load(open(D / "station_queries" / "batch.json"))   # added measurement: all certificates of set S sent together
assert ba["n"] == st["n"] and ba["bytes_one_by_one"] == st["bytes_sum"]
m("StBatchMB", fmt(ba["bytes_xz"] / 1e6, 2)); m("StLayersXzMB", fmt(ba["bytes_layers_xz"] / 1e6, 1)); m("StBatchMin", fint(ba["prove_s_default"] / 60)); m("StBatchMinFast", fint(ba["prove_s_faster"] / 60))
big = int(macros["SuStBig"])
m("SuStBigText", "none was" if big == 0 else f"{big} {'was' if big == 1 else 'were'}")
m("SuStSentence", f"Of the {st['n']} buoy certificates of Section~\\ref{{sec:stations}}, {b1['fit']} fitted into the same three circuits. " + (f"{big} were too large, and " if big else "The other ") + f"{none['stations_t1']} belong to places that are joined at no level, which the circuit does not cover.")
lines = [r"\begin{table}[t]", r"\centering", r"\caption{Answers at the heatwave threshold. Each entry gives the number of pairs and their median certificate size in kB. Cold: at least one of the two cells is below the threshold. Cut: both cells reach it, but cooler water separates them.}",
         r"\label{tab:stations}", r"\footnotesize", r"\setlength{\tabcolsep}{3pt}", r"\begin{tabular}{lrrr}", r"\toprule", r"{\bfseries Pairs} & {\bfseries Joined} & {\bfseries Cold} & {\bfseries Cut} \\", r"\midrule"]
for name, v in ((f"Buoys, 6.5\\,M cells ({st['n']})", st), (f"Buoys, 207\\,M cells ({lg['n']})", lg), (f"Random, 6.5\\,M cells ({ra_['n']})", ra_), (f"Random, 207\\,M cells ({rd_['n']})", rd_)):
    lines.append(name + "".join(f" & {n}" + (f" ({fmt(b / 1e3, 1)})" if b else "") for n, b in zip(v["classes"], v["class_bytes"])) + r" \\")
lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
(OUT / "tab_stations.tex").write_text("\n".join(lines) + "\n")
rows_b = [f"MUR 2015, buoy pairs & 6.5\\,M & {st['n']} & {fint(100 * st['ring_share'])}\\% & {fmt(st['bytes_p50'] / 1e3, 1)} & -- & {fmt(st['over_krt'], 1)} & {fint(st['down_over'])} & {fmt(st['verify_p95'], 2)} & {fmt(st['prove_p95'] / 1e3, 1)} \\\\",
          f"MUR 2015, buoy pairs, large map & 207\\,M & {lg['n']} & {fint(100 * lg['ring_share'])}\\% & {fmt(lg['bytes_p50'] / 1e3, 1)} & -- & -- & {fint(lg['down_over'])} & {fmt(lg['verify_p95'], 2)} & {fmt(lg['prove_p95'] / 1e3, 1)} \\\\"]
(OUT / "tab_workloads.tex").write_text(boldhead("\n".join(x for l in workload_lines for x in (rows_b if l == "@@BUOYS@@" else [l])) + "\n"))

# one line per further test (details in the supplement)
M = macros
further = [
    ("Terrain at four resolutions", "S2", f"64 times the cells made certificates {M['ScaleBlockGrowth']} times larger and tile certificates {M['ScaleTileGrowth']} times. The ordering's median proof was smaller at every resolution (ours {M['ScaleBlockOverKrtLo']} to {M['ScaleBlockOverKrtHi']} times the size)."),
    ("Coastal flood, 13 million cells", "S3", f"Certificates of {M['CoastBigMedKB']}~kB, {M['CoastBigOverKrt']} times the ordering's proofs and {M['CoastBigDownloadOver']} times smaller than the download. Only {M['CoastBigRing']} of {M['CoastBigN']} queries needed a ring."),
    ("Up to four layers and a mask", "S4", f"Certificates of {M['MultiKrtLo']} to {M['MultiKrtHi']} times the ordering's proofs. \\textbf{{Bad case:}} for the difference of two consecutive days, {M['DayKB']}~kB, {M['DayOverKrt']} times the ordering's proof, with {M['DayProvePPS']}~s of proving at the 95th percentile. Commit such a field as its own layer."),
    ("Storage and traffic, five fields", "S4", f"One commitment with its layers takes {M['CatOursMB']}~MB, and five orderings take {M['CatOrdMB']}~MB. At about {M['CatCrossFive']} queries per field, the orderings' smaller proofs have repaid the difference."),
    ("Fixed or recent climatology", "S5", f"On one Pacific window, replacing the 1982--2011 baseline with 1994--2023 disconnected {M['BlLostPct']}\\% of the connected pairs in which both cells stayed warm. \\textbf{{Bad case:}} for {M['BlDownZKB']}~kB of layers, a client with several questions should download."),
    ("Grids built to be hard", "S6", f"\\textbf{{Bad case:}} a one-cell-wide serpentine channel needs a certificate {M['WcSerpX']} times the raster. On a $1024\\times1024$ grid of Proposition~\\ref{{prop:switch}}, one commitment proves $D+A$ with {M['SwSumB']}~bytes and $D-A$ only with more than the layers themselves."),
    ("One tree per layer", "S7", f"Certificates {M['TrX']} times as large as with one joint tree, larger in every query. In exchange, the owner could add a layer without touching the others."),
]
lines = [r"\begin{table*}[t]", r"\centering", r"\caption{Further tests in one line each. Section numbers refer to the supplementary material.}", r"\label{tab:further}", r"\small",
         r"\setlength{\tabcolsep}{5pt}", r"\begin{tabular}{>{\raggedright\arraybackslash}p{0.2\textwidth}l>{\raggedright\arraybackslash}p{0.675\textwidth}}", r"\toprule", r"{\bfseries Test} & {\bfseries Section} & {\bfseries Main result} \\", r"\midrule"]
lines.append("\n\\addlinespace\n".join(f"{a} & {b} & {c} \\\\" for a, b, c in further))
lines += [r"\bottomrule", r"\end{tabular}", r"\end{table*}"]
(OUT / "tab_further.tex").write_text("\n".join(lines) + "\n")

# planar ring search (Corollary 2, Section S10)
RS = {k: [json.loads(l) for l in open(D / "ring_search" / f"{k}.jsonl")] for k in ("random", "hard", "dev200", "buoys")}
m("RsRings", fint(sum(x["rings"] for x in RS["random"]))); m("RsCerts", fint(sum(x["certificates"] for x in RS["random"])))
m("RsHanded", fint(sum(x["handed_over"] for x in RS["random"])))
assert all(x["max_level_over_nodes"] <= 4 for x in RS["random"]) and all(x["ok"] for x in RS["hard"])
for k, pre, size in (("dev200", "RsDev", 200), ("buoys", "RsSt", 550)):
    q = [x for x in RS[k] if x["needs_ring"]]
    assert len(RS[k]) == size and all(x["ok"] and len(set(x["ring"])) == 1 for x in q)
    m(pre + "N", str(len(q))); m(pre + "Scan", fmt(max(x["path_scans_per_cell"] for x in q), 2))
    if k == "dev200":
        m("RsDevPath", fmt(np.median([x["ring_ms"][1] for x in q]) / 1e3, 2)); m("RsDevPlanar", fmt(np.median([x["ring_ms"][2] for x in q]) / 1e3, 2))
        m("RsDevBase", fmt(np.median([x["ring_ms"][0] for x in q]) / 1e3, 2))
        assert all(x["path_scans_per_cell"] <= 1 and x["ring_ms"][2] > x["ring_ms"][1] for x in q)
    else:
        m("RsStOver", str(sum(x["path_scans_per_cell"] > 1 for x in q)))
hard = {(x["family"], x["n"], x["search"]): x for x in RS["hard"]}
assert all(x["ring"] == hard[f, n_, "default"]["ring"] for (f, n_, _), x in hard.items())
for f, pre in (("checker", "RsCk"), ("winding", "RsWd")):
    a_, b_ = hard[f, 1024, "default"], hard[f, 1024, "handover"]
    m(pre + "Base", fint(a_["ring_ms"] / 1e3)); m(pre + "Fast", fmt(b_["ring_ms"] / 1e3, 1))
    m(pre + "BaseMem", fint(a_["peak_mb"] * 1.048576)); m(pre + "FastMem", fint(b_["peak_mb"] * 1.048576))  # peak_mb holds MiB
m("RsMemX", fmt(max(hard[f, 1024, "handover"]["peak_mb"] / hard[f, 1024, "default"]["peak_mb"] for f in ("checker", "winding")), 1))
m("RsWdDef", fmt(hard["winding", 256, "default"]["ring_ms"] / 1e3, 1))
# wording of Sections IV-E and VII: the search of Corollary 1 is slower than the default on the hard grids, and faster on the ten slowest
# queries of every real map
assert all(hard[f, n_, "path"]["ring_ms"] > hard[f, n_, "default"]["ring_ms"] for f, n_, z in hard if z == "path")
for a_, b_ in ((rb_, rp_), (lwq["D"], pr), *([[json.loads(l) for l in open(D / "station_queries" / f"S_{k}.jsonl")] for k in ("block", "path")],)):
    a_, b_ = ([x for x in v if "prove_ms" in x] for v in (a_, b_))
    assert len(a_) == len(b_) and all(y["prove_ms"] < x["prove_ms"] for x, y in sorted(zip(a_, b_), key=lambda z: -z[0]["prove_ms"])[:10])
m("RsWdPath", fint(hard["winding", 256, "path"]["ring_ms"] / 1e3)); m("RsWdSmall", fmt(hard["winding", 256, "handover"]["ring_ms"] / 1e3, 1))

(OUT / "numbers.tex").write_text("".join(f"\\newcommand{{\\{k}}}{{{v}}}\n" for k, v in macros.items()))
print(f"{len(macros)} macros written")
