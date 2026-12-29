//! Prove and verify the paper's query statement with Plonky3 (batch STARK, KoalaBear, FRI).
//!
//!   starkgrid <full_cols> <r0> <c0> <rows> <cols> <pairs.txt> <w1> <w2> <offset> <layer1.i16> <layer2.i16>
//!
//! Environment: BLOWUP (log2, default 1), QUERIES, POW, VERIFIES. Prints one JSON header and one JSON line per query.

use std::time::Instant;

use serde_json::json;
use starkgrid::grid::{Query, Raster};
use starkgrid::stark::{Params, System};

fn status_mb(key: &str) -> f64 {
    let text = std::fs::read_to_string("/proc/self/status").unwrap();
    let line = text.lines().find(|l| l.starts_with(key)).unwrap();
    line.split_whitespace().nth(1).unwrap().parse::<f64>().unwrap() * 1024.0 / 1e6
}

fn ms(t: Instant) -> f64 {
    t.elapsed().as_secs_f64() * 1e3
}

fn env(key: &str, default: usize) -> usize {
    std::env::var(key).map_or(default, |v| v.parse().expect(key))
}

fn main() {
    let a: Vec<String> = std::env::args().skip(1).collect();
    let n = |i: usize| a[i].parse::<usize>().expect("number");
    let z = |i: usize| a[i].parse::<i64>().expect("integer");
    let raster = Raster::read(&a[9..11], n(0), n(1), n(2), n(3), n(4));
    let pairs = std::fs::read_to_string(&a[5]).expect("pairs");
    let d = Params::default();
    let params = Params {
        log_blowup: env("BLOWUP", d.log_blowup),
        queries: env("QUERIES", d.queries),
        pow_bits: env("POW", d.pow_bits),
    };
    let verifies = env("VERIFIES", 20);

    let t = Instant::now();
    let sys = System::commit(raster, params);
    let commit_ms = ms(t);
    let (conjectured, proven) = sys.security_bits();
    println!(
        "{}",
        json!({"header": true, "design": "stark", "rows": n(3), "cols": n(4), "r0": n(1), "c0": n(2),
            "log_height": sys.log_height, "limb_bits": sys.limb_bits, "commit_ms": commit_ms, "root": sys.root(),
            "log_blowup": params.log_blowup, "queries": params.queries, "pow_bits": params.pow_bits,
            "conjectured_bits": conjectured, "proven_bits": proven, "owner_peak_mb": status_mb("VmHWM"),
            "threads": std::thread::available_parallelism().unwrap().get()})
    );
    let _ = std::fs::write("/proc/self/clear_refs", "5");
    for line in pairs.lines() {
        let v: Vec<usize> = line.split_whitespace().map(|x| x.parse().unwrap()).collect();
        let &[sr, sc, ur, uc] = v.as_slice() else { continue };
        let q = Query { w: [z(6), z(7)], offset: z(8), s: sr * n(4) + sc, u: ur * n(4) + uc };
        let t = Instant::now();
        let (level, proof) = sys.prove(&q);
        let prove_ms = ms(t);
        sys.verify(&q, level, &proof).expect("honest proof");
        let t = Instant::now();
        for _ in 0..verifies {
            sys.verify(&q, level, &proof).expect("honest proof");
        }
        let verify_ms = ms(t) / verifies as f64;
        let wrong = level.is_some_and(|b| [b - 1, b + 1].iter().any(|&x| sys.verify(&q, Some(x), &proof).is_ok()));
        println!(
            "{}",
            json!({"s": [sr, sc], "u": [ur, uc], "B": level, "bytes": proof.len(), "prove_ms": prove_ms,
                "verify_ms": verify_ms, "ok": true, "wrong_level_accepted": wrong, "peak_mb": status_mb("VmHWM")})
        );
    }
}
