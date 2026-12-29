//! Right answers are accepted, wrong ones are rejected. Low FRI query counts keep the runs short where thousands of
//! proofs are made; they do not change which statements hold.

use rand::rngs::SmallRng;
use rand::{RngExt, SeedableRng};
use starkgrid::grid::{Marks, Query, Raster, VOID};
use starkgrid::stark::{Params, System};

const FAST: Params = Params { log_blowup: 1, queries: 30, pow_bits: 0 };

fn random_raster(rng: &mut SmallRng, rows: usize, cols: usize, span: i16, voids: f64) -> Raster {
    let mut layer = || (0..rows * cols).map(|_| if rng.random_bool(voids) { VOID } else { rng.random_range(-span..=span) }).collect();
    Raster { rows, cols, layers: [layer(), layer()] }
}

/// Critical level by trying every threshold, independent of the prover's search.
fn oracle(g: &Raster, q: &Query) -> Option<i64> {
    let f = g.field(q);
    let mut levels: Vec<i64> = f.iter().flatten().copied().collect();
    levels.sort_unstable();
    levels.dedup();
    levels.into_iter().rev().find(|&t| {
        let on = |i: usize| f[i].is_some_and(|v| v >= t);
        let mut seen = vec![false; f.len()];
        let mut stack = if on(q.s) { vec![q.s] } else { vec![] };
        while let Some(i) = stack.pop() {
            if !std::mem::replace(&mut seen[i], true) {
                stack.extend(g.neighbors(i).filter(|&j| on(j)));
            }
        }
        seen[q.u]
    })
}

fn random_query(rng: &mut SmallRng, n: usize) -> Query {
    let mut w = || rng.random_range(-3..=3);
    let w = [w(), w()];
    Query { w, offset: rng.random_range(-20..=20), s: rng.random_range(0..n), u: rng.random_range(0..n) }
}

#[test]
fn right_levels_accepted_wrong_levels_rejected() {
    let mut rng = SmallRng::seed_from_u64(1);
    let (mut bottoms, mut same) = (0, 0);
    for _ in 0..150 {
        let (rows, cols) = (rng.random_range(1..=12), rng.random_range(2..=12));
        let voids = if rng.random_bool(0.5) { 0.25 } else { 0.0 };
        let sys = System::commit(random_raster(&mut rng, rows, cols, 6, voids), FAST);
        for _ in 0..4 {
            let q = random_query(&mut rng, rows * cols);
            let (level, proof) = sys.prove(&q);
            assert_eq!(level, oracle(&sys.raster, &q));
            sys.verify(&q, level, &proof).expect("right level");
            bottoms += level.is_none() as usize;
            same += (q.s == q.u) as usize;
            let b = level.unwrap_or(0);
            for claim in [Some(b - 1), Some(b + 1), Some(b + 40), Some(b - 40), None] {
                if claim != level {
                    assert!(sys.verify(&q, claim, &proof).is_err(), "replayed proof, claim {claim:?}");
                    assert!(sys.verify(&q, claim, &sys.prove_claim(&q, claim)).is_err(), "new proof, claim {claim:?}");
                }
            }
        }
    }
    assert!(bottoms > 20 && same > 5, "{bottoms} {same}");
}

/// On 2 x 2 and 2 x 3 grids, try every choice of the sets p and c for wrong levels. The other columns are then
/// forced (w and r) or fixed by s and u, so no witness is left out.
#[test]
fn no_witness_for_a_wrong_level() {
    let mut rng = SmallRng::seed_from_u64(2);
    let mut tried = 0;
    for (cols, rounds) in [(2, 12), (3, 2)] {
        for _ in 0..rounds {
            let sys = System::commit(random_raster(&mut rng, 2, cols, 2, 0.15), FAST);
            let n = 2 * cols;
            let q = Query { w: [1, -1], ..random_query(&mut rng, n) };
            let (f, level) = (sys.raster.field(&q), oracle(&sys.raster, &q));
            let b = level.unwrap_or(q.offset);
            for claim in [Some(b - 1), Some(b), Some(b + 1), None] {
                let mut accepted = 0;
                for bits in 0..1u32 << (2 * n) {
                    let p: Vec<bool> = (0..n).map(|i| bits >> i & 1 == 1).collect();
                    let c: Vec<bool> = (0..n).map(|i| bits >> (n + i) & 1 == 1).collect();
                    let touch = |i: usize| i == q.s || sys.raster.neighbors(i).any(|j| c[j]);
                    let w: Vec<i8> = (0..n).map(|i| if touch(i) { f[i].is_some() as i8 - c[i] as i8 } else { 0 }).collect();
                    let raw = |i: usize| q.offset + sys.raster.layers[0][i] as i64 - sys.raster.layers[1][i] as i64;
                    let d = |i: usize| raw(i) - claim.unwrap_or(starkgrid::air::BOTTOM);
                    let r = (0..n).map(|i| if p[i] { d(i) } else if w[i] != 0 { -d(i) } else { 0 }).collect();
                    let proof = sys.prove_marks(&q, claim, &Marks { c, p, w, r });
                    accepted += sys.verify(&q, claim, &proof).is_ok() as usize;
                    tried += 1;
                }
                assert_eq!(accepted > 0, claim == level, "claim {claim:?}, level {level:?}, {accepted} accepted");
            }
        }
    }
    println!("{tried} witnesses tried");
}

#[test]
fn altered_proofs_queries_and_rasters_rejected() {
    let mut rng = SmallRng::seed_from_u64(3);
    let raster = random_raster(&mut rng, 16, 16, 300, 0.05);
    let q = Query { w: [1, -1], offset: 7, s: 3, u: 250 };
    let sys = System::commit(raster, Params::default());
    let (level, proof) = sys.prove(&q);
    sys.verify(&q, level, &proof).expect("honest proof");
    for _ in 0..400 {
        let mut bad = proof.clone();
        let at = rng.random_range(0..bad.len());
        bad[at] ^= 1 << rng.random_range(0..8);
        // A flipped byte may still decode to the same field elements only if decoding is not canonical.
        assert!(sys.verify(&q, level, &bad).is_err(), "byte {at}");
    }
    assert!(sys.verify(&q, level, &proof[..proof.len() - 1]).is_err());
    for other in [Query { w: [1, -2], ..q }, Query { offset: 8, ..q }, Query { s: 4, ..q }, Query { s: q.u, u: q.s, ..q }] {
        assert!(sys.verify(&other, level, &proof).is_err());
    }
    // One changed cell far from the answer changes the commitment.
    let mut layers = sys.raster.layers.clone();
    layers[0][100] = layers[0][100].wrapping_add(1);
    let changed = System::commit(Raster { rows: 16, cols: 16, layers }, Params::default());
    assert_ne!(changed.root(), sys.root());
    assert!(changed.verify(&q, level, &proof).is_err());
}
