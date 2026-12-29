//! The paper's query statement as an AIR with one row per raster cell, in row-major order.
//!
//! Public values: w1, w2, offset, B, bottom flag, s, u. The raster is in preprocessed columns, which the owner
//! commits once; no query changes them. The prover supplies, per cell:
//!   p   membership in a set where s and u have one neighbor and every other member has two (it joins s to u),
//!   c   membership in a set that contains s (unless s itself is at most B) and not u,
//!   w   a mark on every defined cell outside c that touches c (or is s),
//!   r   a nonnegative slack in range-checked limbs: f - B on p, B - f on w.
//! p shows connection at B; c and w show separation at B + 1. Left and right neighbors are the adjacent rows;
//! upper and lower neighbors are copied in through a permutation argument keyed by the cell index.

use p3_air::{Air, AirBuilder, BaseAir, WindowAccess};
use p3_field::PrimeCharacteristicRing;
use p3_koala_bear::KoalaBear;
use p3_lookup::{Count, InteractionBuilder};
use p3_matrix::dense::RowMajorMatrix;

use crate::grid::{Marks, Query, Raster};

type F = KoalaBear;

/// |offset| + 32768 (|w1| + |w2|) must stay below this, so that every difference is exact in the 31-bit field.
pub const DOMAIN: i64 = 1 << 28;
/// Public B when s and u are connected at no level: below every field value.
pub const BOTTOM: i64 = -DOMAIN - 1;
pub const SLACK_BITS: usize = 30;

const PRE: usize = 8;
const L1: usize = 0;
const L2: usize = 1;
const DEF: usize = 2;
const ID: usize = 3;
const LEFT: usize = 4;
const RIGHT: usize = 5;
const UP: usize = 6;
const DOWN: usize = 7;

const C: usize = 0;
const P: usize = 1;
const CL: usize = 2;
const PL: usize = 3;
const CU: usize = 4;
const PU: usize = 5;
const CD: usize = 6;
const PD: usize = 7;
const W: usize = 8;
const HS: usize = 9;
const HU: usize = 10;
const ACC: usize = 11;
const LIMB: usize = 12;

#[derive(Clone)]
pub enum GridAir {
    /// One row per cell. The verifier's copy has no `pre`; it knows the raster only by its commitment.
    Cells { cols: usize, limb_bits: usize, pre: Option<RowMajorMatrix<F>> },
    /// The range table 0..2^limb_bits.
    Range { limb_bits: usize },
}

impl BaseAir<F> for GridAir {
    fn width(&self) -> usize {
        match self {
            Self::Cells { limb_bits, .. } => LIMB + SLACK_BITS / limb_bits,
            Self::Range { .. } => 1,
        }
    }
    fn num_public_values(&self) -> usize {
        match self {
            Self::Cells { .. } => 7,
            Self::Range { .. } => 0,
        }
    }
    fn preprocessed_width(&self) -> usize {
        match self {
            Self::Cells { .. } => PRE,
            Self::Range { .. } => 1,
        }
    }
    fn preprocessed_trace(&self) -> Option<RowMajorMatrix<F>> {
        match self {
            Self::Cells { pre, .. } => pre.clone(),
            Self::Range { limb_bits } => Some(RowMajorMatrix::new((0..1u32 << limb_bits).map(F::from_u32).collect(), 1)),
        }
    }
    fn preprocessed_next_row_columns(&self) -> Vec<usize> {
        vec![]
    }
}

impl<AB: AirBuilder<F = F> + InteractionBuilder> Air<AB> for GridAir {
    fn eval(&self, b: &mut AB) {
        let main = b.main();
        let pre: Vec<AB::Expr> = b.preprocessed().current_slice().iter().map(|&v| v.into()).collect();
        let x: Vec<AB::Expr> = main.current_slice().iter().map(|&v| v.into()).collect();
        let (cols, limb_bits) = match self {
            Self::Range { .. } => {
                b.push_interaction("range", [pre[0].clone()], Count::provided(-x[0].clone()));
                return;
            }
            Self::Cells { cols, limb_bits, .. } => (*cols, *limb_bits),
        };
        let next: Vec<AB::Expr> = main.next_slice().iter().map(|&v| v.into()).collect();
        let pi: Vec<AB::Expr> = b.public_values().iter().map(|&v| v.into()).collect();
        let [w1, w2, offset, level, bot, s, u] = <[AB::Expr; 7]>::try_from(pi).ok().unwrap();
        let k = |v: u32| AB::Expr::from(F::from_u32(v));

        for i in [C, P, HS, HU] {
            b.assert_bool(x[i].clone());
        }
        // Neighbor values. The cell above row i is row i - cols; it sends its marks to both vertical neighbors.
        b.when_transition().assert_eq(next[CL].clone(), x[C].clone());
        b.when_transition().assert_eq(next[PL].clone(), x[P].clone());
        let stride = k(cols as u32);
        b.push_interaction(
            "vertical",
            [pre[ID].clone(), x[C].clone(), x[P].clone()],
            Count::bounded(pre[UP].clone() + pre[DOWN].clone(), 2),
        );
        b.push_interaction(
            "vertical",
            [pre[ID].clone() - stride.clone(), x[CU].clone(), x[PU].clone()],
            Count::bounded(-pre[UP].clone(), 1),
        );
        b.push_interaction(
            "vertical",
            [pre[ID].clone() + stride, x[CD].clone(), x[PD].clone()],
            Count::bounded(-pre[DOWN].clone(), 1),
        );
        let around = |own: usize, left: usize, up: usize, down: usize| {
            pre[LEFT].clone() * x[left].clone()
                + pre[RIGHT].clone() * next[own].clone()
                + pre[UP].clone() * x[up].clone()
                + pre[DOWN].clone() * x[down].clone()
        };

        // Exactly one start row (id = s) and one end row (id = u). Both are on the path; u is outside c.
        let off = k(1) - bot - x[P].clone();
        b.assert_zero(x[HS].clone() * ((pre[ID].clone() - s) * k(4) + off.clone()));
        b.assert_zero(x[HU].clone() * ((pre[ID].clone() - u) * k(8) + off * k(2) + x[C].clone()));
        let hot = |r: &[AB::Expr]| r[HS].clone() + r[HU].clone() * k(2);
        b.when_first_row().assert_eq(x[ACC].clone(), hot(&x));
        b.when_transition().assert_eq(next[ACC].clone(), x[ACC].clone() + hot(&next));
        b.when_last_row().assert_eq(x[ACC].clone(), k(3));

        // Path cells are defined and have two path neighbors, one at an endpoint, none if s = u.
        let degree = around(P, PL, PU, PD) + x[HS].clone() + x[HU].clone() - k(2) + (k(1) - pre[DEF].clone()) * k(8);
        b.assert_zero(x[P].clone() * degree);
        // A defined cell that touches c (or is s) is in c or marked w.
        let touch = around(C, CL, CU, CD) + x[HS].clone();
        b.assert_zero(touch * (pre[DEF].clone() - x[C].clone() - x[W].clone()));

        // f >= B on p and f <= B on w.
        let mut r = k(0);
        for (j, limb) in x[LIMB..].iter().enumerate() {
            r += limb.clone() * k(1 << (j * limb_bits));
            b.push_interaction("range", [limb.clone()], 1);
        }
        let d = offset + w1 * pre[L1].clone() + w2 * pre[L2].clone() - level;
        b.assert_zero(x[P].clone() * (d.clone() - r.clone()));
        b.assert_zero(x[W].clone() * (d + r));
    }
}

/// The owner's columns. Rows after the last cell are undefined cells without neighbors.
pub fn preprocessed(g: &Raster, height: usize) -> RowMajorMatrix<F> {
    let (n, m) = (g.len(), g.cols);
    let mut v = F::zero_vec(height * PRE);
    for (i, row) in v.chunks_exact_mut(PRE).enumerate() {
        row[ID] = F::from_usize(i);
        if i < n {
            row[L1] = F::from_i16(g.layers[0][i]);
            row[L2] = F::from_i16(g.layers[1][i]);
            row[DEF] = F::from_bool(g.defined(i));
            row[LEFT] = F::from_bool(i % m > 0);
            row[RIGHT] = F::from_bool(i % m < m - 1);
            row[UP] = F::from_bool(i >= m);
            row[DOWN] = F::from_bool(i + m < n);
        }
    }
    RowMajorMatrix::new(v, PRE)
}

/// The prover's columns and the multiplicities of the range table.
pub fn trace(g: &Raster, q: &Query, k: &Marks, height: usize, limb_bits: usize) -> [RowMajorMatrix<F>; 2] {
    let (n, m, limbs) = (g.len(), g.cols, SLACK_BITS / limb_bits);
    let width = LIMB + limbs;
    let mut v = F::zero_vec(height * width);
    let mut count = vec![0u32; 1 << limb_bits];
    let mut acc = 0u32;
    for (i, row) in v.chunks_exact_mut(width).enumerate() {
        if i < n {
            row[C] = F::from_bool(k.c[i]);
            row[P] = F::from_bool(k.p[i]);
            if i >= m {
                row[CU] = F::from_bool(k.c[i - m]);
                row[PU] = F::from_bool(k.p[i - m]);
            }
            if i + m < n {
                row[CD] = F::from_bool(k.c[i + m]);
                row[PD] = F::from_bool(k.p[i + m]);
            }
            row[W] = F::from_i8(k.w[i]);
            row[HS] = F::from_bool(i == q.s);
            row[HU] = F::from_bool(i == q.u);
            acc += (i == q.s) as u32 + 2 * (i == q.u) as u32;
        }
        if i > 0 && i <= n {
            row[CL] = F::from_bool(k.c[i - 1]);
            row[PL] = F::from_bool(k.p[i - 1]);
        }
        row[ACC] = F::from_u32(acc);
        let r = if i < n { k.r[i].max(0) as usize } else { 0 };
        for j in 0..limbs {
            let limb = (r >> (j * limb_bits)) & ((1 << limb_bits) - 1);
            row[LIMB + j] = F::from_usize(limb);
            count[limb] += 1;
        }
    }
    let table = count.into_iter().map(F::from_u32).collect();
    [RowMajorMatrix::new(v, width), RowMajorMatrix::new(table, 1)]
}

pub fn publics(q: &Query, level: Option<i64>) -> Vec<F> {
    [q.w[0], q.w[1], q.offset, level.unwrap_or(BOTTOM), level.is_none() as i64, q.s as i64, q.u as i64]
        .map(F::from_i64)
        .to_vec()
}
