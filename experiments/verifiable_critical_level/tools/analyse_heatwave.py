"""Per-query comparison for a two-layer query-time field (A - C): ad-hoc block certificate vs the exact
single-layer certificate on the precomputed field, the owner-precomputed ordering (krt_baseline), and
downloading the compressed layers.

  python tools/analyse_heatwave.py <adhoc.jsonl> <exact.jsonl> <krt.jsonl> <rows> <cols> <out.json> <layer.i16>...
"""
import json, sys, zlib
import numpy as np


def load(p):
    rows = [json.loads(l) for l in open(p)]
    return [r for r in rows if r.get("header")], [r for r in rows if not r.get("header")]


def best(rows):
    out = {}
    for r in rows:
        k = tuple(r["s"] + r["u"])
        if k not in out or r["bytes"] < out[k]["bytes"]:
            out[k] = r
    return out


def main():
    ha, ad = load(sys.argv[1]); he, ex = load(sys.argv[2]); hk, kr = load(sys.argv[3])
    rows, cols, out = int(sys.argv[4]), int(sys.argv[5]), sys.argv[6]
    layers = [np.fromfile(p, "<i2").reshape(rows, cols) for p in sys.argv[7:]]
    all_ok = all(r.get("ok") for r in ad + ex)
    A, E = best(ad), best(ex)
    K = {tuple(r["s"] + r["u"]): r for r in kr}
    import numcodecs
    blosc = numcodecs.Blosc(cname="lz4", clevel=5, shuffle=1)
    dl_lz4 = sum(len(blosc.encode(np.ascontiguousarray(x))) for x in layers)
    dl_zlib = sum(len(zlib.compress(x.tobytes(), 6)) for x in layers)
    recs = []
    n_agree = 0
    for k, a in A.items():
        e, q = E[k], K[k]
        agree = a["B"] == e["B"] == q["B"] and bool(a.get("ok")) and bool(e.get("ok"))
        all_ok &= agree
        n_agree += agree
        r0, r1 = sorted((k[0], k[2])); c0, c1 = sorted((k[1], k[3]))
        bbox = sum(len(zlib.compress(np.ascontiguousarray(x[r0:r1 + 1, c0:c1 + 1]).tobytes(), 6)) for x in layers)
        recs.append(dict(kind=a["kind"], adhoc=a["bytes"], exact=e["bytes"], krt=q["bytes"], bbox_zlib=bbox,
                         prove=a["prove_ms"], verify=a["verify_ms"], b=a.get("b")))
    def med(key, sel=lambda r: True):
        v = [r[key] for r in recs if sel(r)]
        return float(np.median(v)) if v else None
    ratio = lambda num, den, sel=lambda r: True: float(np.median([r[num] / r[den] for r in recs if sel(r)]))
    ring = lambda r: r["kind"] == 0
    endp = lambda r: r["kind"] != 0
    hb = {h["b"]: h for h in ha}
    res = dict(
        all_ok=bool(all_ok), n_agree=int(n_agree), n=len(recs), ring_share=sum(map(ring, recs)) / len(recs),
        adhoc_median=med("adhoc"), adhoc_ring=med("adhoc", ring), adhoc_end=med("adhoc", endp),
        adhoc_p95=float(np.percentile([r["adhoc"] for r in recs], 95)),
        exact_median=med("exact"), exact_ring=med("exact", ring), exact_end=med("exact", endp),
        krt_median=med("krt"),
        adhoc_over_exact=ratio("adhoc", "exact"), adhoc_over_exact_ring=ratio("adhoc", "exact", ring),
        adhoc_over_exact_end=ratio("adhoc", "exact", endp),
        adhoc_over_krt=ratio("adhoc", "krt"), adhoc_over_krt_ring=ratio("adhoc", "krt", ring), adhoc_over_krt_end=ratio("adhoc", "krt", endp),
        download_lz4=dl_lz4, download_zlib=dl_zlib, bbox_zlib_median=med("bbox_zlib"),
        download_over_adhoc=float(np.median([dl_lz4 / r["adhoc"] for r in recs])),
        bbox_over_adhoc=float(np.median([r["bbox_zlib"] / r["adhoc"] for r in recs])),
        prove_p50=float(np.median([r["prove"] for r in recs])), prove_p95=float(np.percentile([r["prove"] for r in recs], 95)),
        verify_p50=float(np.median([r["verify"] for r in recs])), verify_p95=float(np.percentile([r["verify"] for r in recs], 95)),
        owner_tree_ms={b: h["tree_ms"] + h["pyramid_ms"] for b, h in hb.items()},
        owner_storage_frac={b: h["hash_bytes"] / h["raster_bytes"] for b, h in hb.items()},
        krt_build_ms=hk[0]["tree_ms"] + hk[0]["hash_ms"], krt_storage_x=hk[0]["storage_bytes"] / hk[0]["raster_bytes"] * 0 + hk[0]["storage_bytes"] / (rows * cols * 2),
        krt_storage_bytes=hk[0]["storage_bytes"],
    )
    # break-even: queries per field at which the precomputed ordering's extra storage equals the extra bytes our
    # certificates send (mean over queries)
    extra = np.mean([r["adhoc"] - r["krt"] for r in recs])
    res["mean_extra_bytes_per_query"] = float(extra)
    res["breakeven_queries"] = float(hk[0]["storage_bytes"] / extra) if extra > 0 else None
    json.dump(dict(summary=res, queries=recs), open(out, "w"), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
