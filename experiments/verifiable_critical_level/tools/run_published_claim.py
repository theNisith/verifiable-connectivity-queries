"""Added test: a published claim about the 2014 warm anomaly off Oregon (plan in preregistration/published_claim_2014.md).

  python tools/run_published_claim.py <work dir> <out dir> [step ...]

Steps, in this order (all by default):
  layers   fetch the public MUR chunks and build the four layers of every day (tools/data/mur_season.py)
  bench    certify the main pair in all six fields, one process at a time (the reported times)
  pairs    certify all 27 pairs in the field H1
  separate prove the main pair again, write manifests and certificates, and check each in a separate verifier process
  check    compare every level with SciPy component labeling and with the precomputed ordering
  sizes    compressed sizes of the layers and of the bounding box
  summary  apply the decision rule and write published_claim.json
"""
import datetime as dt
import json
import subprocess
import sys
import zlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numcodecs
import numpy as np
from scipy import ndimage

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "tools" / "data"))
import mur_season as ms

EXE, KRT = HERE / "native" / "vcl_native", HERE / "native" / "krt_baseline"
FIRST, LAST, LAT, LON = "2014-06-01", "2014-10-31", 7, 1
ROWS, COLS, VOID, JOBS = ms.R, ms.C, ms.VOID, 4
FIELDS = {"A": (1, 0, -1, 0), "H1": (1, -1, 0, 0), "H2": (1, -2, 1, 0), "H3": (1, -3, 2, 0), "H4": (1, -4, 3, 0),
          "T": (100, 0, -100, -129)}  # weights over (SST, P90, mean, standard deviation)
OFFSHORE = [(r, c) for r in (642, 892, 1142) for c in (149, 399, 649)]  # 47.5, 45, 42.5 N by 142.5, 140, 137.5 W
SHELF = {"study": (929, 1962), "buoy": (924, 1946), "NH5": (927, 1981)}
S, U = (892, 149), SHELF["study"]
RULE = (dt.date(2014, 9, 11), dt.date(2014, 9, 17))
DAYS = [f"{d:%Y%m%d}" for d in ms.days(FIRST, LAST)]


def layers(work, day):
    return [work / "layers" / f"{day}_{k}.i16" for k in ms.LAYERS]


def spec(name):
    return ",".join(map(str, FIELDS[name]))


def field(work, day, name):
    x = [np.fromfile(p, "<i2").reshape(ROWS, COLS) for p in layers(work, day)]
    f = sum(w * a.astype(np.int32) for w, a in zip(FIELDS[name], x) if w)
    return f, x[0] != VOID


def bench(work, day, name, pairs, tmp):
    pf = tmp / f"{day}_{name}_{len(pairs)}.txt"
    pf.write_text("".join("%d %d %d %d\n" % (*s, *u) for s, u in pairs))
    r = subprocess.run([str(EXE), "bench", str(ROWS), str(COLS), "3", "block", spec(name), str(pf), *map(str, layers(work, day))],
                       capture_output=True, text=True, check=True)
    head, *q = [json.loads(l) for l in r.stdout.splitlines()]
    assert len(q) == len(pairs)
    return [dict(day=day, field=name, root=head["root"], owner_ms=head["pyramid_ms"] + head["tree_ms"],
                 hash_bytes=head["hash_bytes"], **d) for d in q]


def layers_job(a):
    work, day = a
    if not all(p.exists() for p in layers(work, day)):
        ms.build(work / "chunks", LAT, LON, dt.datetime.strptime(day, "%Y%m%d").date(), work / "layers")


def pairs_job(a):
    work, day = a
    return bench(work, day, "H1", [(s, u) for s in OFFSHORE for u in SHELF.values()], work / "tmp")


def separate_job(a):
    work, out, day = a
    res = []
    for name in FIELDS:
        man, cert = out / "certificates" / f"{day}.manifest", out / "certificates" / f"{day}_{name}.cert"
        q = list(map(str, (*S, *U)))
        subprocess.run([str(EXE), "prove", str(ROWS), str(COLS), "3", "block", spec(name), *q, str(man) + "." + name, str(cert),
                        *map(str, layers(work, day))], capture_output=True, check=True)
        new = Path(str(man) + "." + name)
        text = new.read_text()
        new.unlink()
        assert not man.exists() or man.read_text() == text, "the manifest depends on the field"
        man.write_text(text)
        r = subprocess.run([str(EXE), "verify", str(man), str(cert), spec(name), *q], capture_output=True, text=True)
        res.append(dict(day=day, field=name, verdict=r.stdout.strip(), bytes=cert.stat().st_size))
    return res


def check_job(a):
    """Levels of the main pair in every field and of the 27 pairs in H1: labeling at B and B + 1, and the ordering."""
    work, day, rows = a
    res = []
    for name in FIELDS:
        f, ok = field(work, day, name)
        q = [r for r in rows if r["field"] == name]
        cache = {}

        def joined(t, s, u):
            if t not in cache:
                cache[t] = ndimage.label((f >= t) & ok)[0]
            lab = cache[t]
            return bool(lab[s] != 0 and lab[s] == lab[u])

        krt = None
        if np.abs(f[ok]).max() < 32768:
            fp, pf = work / "tmp" / f"{day}_{name}.i16", work / "tmp" / f"{day}_{name}_krt.txt"
            np.where(ok, f, VOID).astype("<i2").tofile(fp)
            pf.write_text("".join("%d %d %d %d\n" % (*r["s"], *r["u"]) for r in q))
            o = subprocess.run([str(KRT), str(ROWS), str(COLS), "4", str(pf), str(fp)], capture_output=True, text=True, check=True).stdout
            krt = [json.loads(l) for l in o.splitlines()]
            fp.unlink()
        for k, r in enumerate(q):
            s, u = tuple(r["s"]), tuple(r["u"])
            d = dict(day=day, field=name, main=r["main"], s=r["s"], u=r["u"], B=r["B"], fs=int(f[s]), fu=int(f[u]),
                     labeling=joined(r["B"], s, u) and not joined(r["B"] + 1, s, u), joined=joined(1, s, u))
            if krt:
                d.update(ordering=krt[k + 1]["B"] == r["B"], ordering_bytes=krt[k + 1]["bytes"], ordering_storage=krt[0]["storage_bytes"],
                         ordering_build_ms=krt[0]["tree_ms"] + krt[0]["hash_ms"])
            res.append(d)
    return res


def sizes_job(a):
    work, day = a
    x = [np.fromfile(p, "<i2").reshape(ROWS, COLS) for p in layers(work, day)]
    r0, r1, c0, c1 = min(S[0], U[0]), max(S[0], U[0]), min(S[1], U[1]), max(S[1], U[1])
    return dict(day=day, lz4=[len(numcodecs.Blosc("lz4", 5, 1).encode(v)) for v in x],
                zstd9_bitshuffle=[len(numcodecs.Blosc("zstd", 9, 2).encode(v)) for v in x],
                bbox_zlib=[len(zlib.compress(np.ascontiguousarray(v[r0:r1 + 1, c0:c1 + 1]).tobytes(), 6)) for v in x])


def parallel(job, args):
    with ProcessPoolExecutor(JOBS) as ex:
        out = []
        for k, r in enumerate(ex.map(job, args)):
            out += r if isinstance(r, list) else [r]
            if k % 25 == 24:
                print(job.__name__, k + 1, flush=True)
        return out


def save(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def read(path):
    return [json.loads(l) for l in open(path)]


def arrival(joined):
    """First day of the first run of at least five joined days that starts after the first day of the period."""
    for k in range(1, len(DAYS) - 4):
        if not joined[DAYS[k - 1]] and all(joined[d] for d in DAYS[k:k + 5]):
            return DAYS[k]
    return None


def summary(out):
    main_q, pair_q, sep, chk, siz = (read(out / f"{n}.jsonl") for n in ("bench", "pairs", "separate", "check", "sizes"))
    pct = lambda v, p: float(np.percentile(np.array(v, float), p))
    res = dict(days=len(DAYS), certificates=len(main_q), pair_certificates=len(pair_q),
               verified=sum(r["ok"] for r in main_q), pairs_verified=sum(r["ok"] for r in pair_q),
               separate_accepted=sum(s["verdict"] == f"ACCEPT {m['B']}" and s["bytes"] == m["bytes"] for s, m in zip(sep, main_q)),
               labeling_agrees=sum(r["labeling"] for r in chk), checked=len(chk),
               ordering_agrees=sum(r.get("ordering", False) for r in chk), ordering_checked=sum("ordering" in r for r in chk),
               one_root_per_day=all(len({r["root"] for r in main_q + pair_q if r["day"] == d}) == 1 for d in DAYS))
    info = {(r["day"], r["field"]): r for r in chk if r["main"]}
    res["fields"] = {}
    for name in FIELDS:
        q = [r for r in main_q if r["field"] == name]
        joined = {r["day"]: r["B"] >= 1 for r in q}
        res["fields"][name] = dict(
            arrival=arrival(joined), joined_before_0914=sum(joined[d] for d in DAYS if d < "20140914"), days_before=sum(d < "20140914" for d in DAYS),
            joined_from_0914=sum(joined[d] for d in DAYS if d >= "20140914"), days_from=sum(d >= "20140914" for d in DAYS),
            not_joined_but_both_above=[r["day"] for r in q if r["B"] < 1 and min(info[r["day"], name]["fs"], info[r["day"], name]["fu"]) >= 1],
            rings=sum(r["kind"] == 0 for r in q), bytes_p50=pct([r["bytes"] for r in q], 50), bytes_max=max(r["bytes"] for r in q),
            bytes_total=sum(r["bytes"] for r in q), prove_ms_p50=pct([r["prove_ms"] for r in q], 50), prove_ms_p95=pct([r["prove_ms"] for r in q], 95),
            verify_ms_p50=pct([r["verify_ms"] for r in q], 50), verify_ms_p95=pct([r["verify_ms"] for r in q], 95))
    a = res["fields"]["H1"]["arrival"]
    res["rule"] = dict(arrival=a, supported=bool(a) and RULE[0] <= dt.datetime.strptime(a, "%Y%m%d").date() <= RULE[1])
    res["pairs"] = []
    for s in OFFSHORE:
        for nm, u in SHELF.items():
            q = {r["day"]: r for r in pair_q if tuple(r["s"]) == s and tuple(r["u"]) == u}
            j = {d: q[d]["B"] >= 1 for d in DAYS}
            res["pairs"].append(dict(s=s, shelf=nm, arrival=arrival(j), joined_before_0914=sum(j[d] for d in DAYS if d < "20140914"),
                                     joined_from_0914=sum(j[d] for d in DAYS if d >= "20140914")))
    allb = [r["bytes"] for r in main_q]
    res["all"] = dict(bytes_total=sum(allb), bytes_p50=pct(allb, 50), bytes_max=max(allb),
                      prove_ms_p50=pct([r["prove_ms"] for r in main_q], 50), prove_ms_p95=pct([r["prove_ms"] for r in main_q], 95),
                      prove_ms_max=max(r["prove_ms"] for r in main_q), prove_s_total=sum(r["prove_ms"] for r in main_q) / 1e3,
                      verify_ms_p50=pct([r["verify_ms"] for r in main_q], 50), verify_ms_p95=pct([r["verify_ms"] for r in main_q], 95),
                      verify_ms_total=sum(r["verify_ms"] for r in main_q), owner_ms_p50=pct([r["owner_ms"] for r in main_q], 50),
                      hash_bytes_per_day=main_q[0]["hash_bytes"])
    res["download"] = {c: dict(two_layers=sum(sum(r[c][:2]) for r in siz), four_layers=sum(sum(r[c]) for r in siz)) for c in ("lz4", "zstd9_bitshuffle", "bbox_zlib")}
    (out / "published_claim.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


def main():
    work, out = Path(sys.argv[1]), Path(sys.argv[2])
    steps = sys.argv[3:] or ["layers", "bench", "pairs", "separate", "check", "sizes", "summary"]
    for p in (work / "layers", work / "tmp", out / "certificates"):
        p.mkdir(parents=True, exist_ok=True)
    if "layers" in steps:
        ms.fetch(work / "chunks", LAT, LON, FIRST, LAST)
        parallel(layers_job, [(work, d) for d in DAYS])
    if "bench" in steps:
        rows = []
        for d in DAYS:
            for name in FIELDS:
                rows += bench(work, d, name, [(S, U)], work / "tmp")
            print("bench", d, flush=True)
        save(out / "bench.jsonl", rows)
    if "pairs" in steps:
        save(out / "pairs.jsonl", parallel(pairs_job, [(work, d) for d in DAYS]))
    if "separate" in steps:
        save(out / "separate.jsonl", parallel(separate_job, [(work, out, d) for d in DAYS]))
    if "check" in steps:
        by = {d: [] for d in DAYS}
        for main_pair, n in ((True, "bench"), (False, "pairs")):
            for r in read(out / f"{n}.jsonl"):
                by[r["day"]].append(dict(r, main=main_pair))
        save(out / "check.jsonl", parallel(check_job, [(work, d, by[d]) for d in DAYS]))
    if "sizes" in steps:
        save(out / "sizes.jsonl", parallel(sizes_job, [(work, d) for d in DAYS]))
    if "summary" in steps:
        summary(out)


if __name__ == "__main__":
    main()
