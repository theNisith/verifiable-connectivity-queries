//! The raster window, the reference search for the critical level, and the prover's marks.

use std::cmp::Reverse;
use std::collections::{BinaryHeap, VecDeque};

pub const VOID: i16 = -32768;

pub struct Raster {
    pub rows: usize,
    pub cols: usize,
    pub layers: [Vec<i16>; 2],
}

/// A query-time field over both layers and a pair of cells (row * cols + col).
#[derive(Clone, Copy, Debug)]
pub struct Query {
    pub w: [i64; 2],
    pub offset: i64,
    pub s: usize,
    pub u: usize,
}

/// The prover's per-cell values; see `air.rs` for their meaning.
pub struct Marks {
    pub c: Vec<bool>,
    pub p: Vec<bool>,
    pub w: Vec<i8>, // 0 or 1 from an honest prover
    pub r: Vec<i64>,
}

impl Raster {
    pub fn read(paths: &[String], full_cols: usize, r0: usize, c0: usize, rows: usize, cols: usize) -> Self {
        let cut = |p: &String| {
            let raw = std::fs::read(p).expect("layer file");
            let mut v = Vec::with_capacity(rows * cols);
            for i in 0..rows {
                let at = 2 * ((r0 + i) * full_cols + c0);
                v.extend(raw[at..at + 2 * cols].chunks_exact(2).map(|b| i16::from_le_bytes([b[0], b[1]])));
            }
            v
        };
        Self { rows, cols, layers: [cut(&paths[0]), cut(&paths[1])] }
    }

    pub fn len(&self) -> usize {
        self.rows * self.cols
    }

    pub fn defined(&self, i: usize) -> bool {
        self.layers.iter().all(|l| l[i] != VOID)
    }

    /// Field values, `None` where a layer is void.
    pub fn field(&self, q: &Query) -> Vec<Option<i64>> {
        (0..self.len())
            .map(|i| self.defined(i).then(|| q.offset + q.w[0] * self.layers[0][i] as i64 + q.w[1] * self.layers[1][i] as i64))
            .collect()
    }

    pub fn neighbors(&self, i: usize) -> impl Iterator<Item = usize> + use<> {
        let (n, m) = (self.len(), self.cols);
        [
            (i >= m).then(|| i - m),
            (i + m < n).then(|| i + m),
            (i % m > 0).then(|| i - 1),
            (i % m < m - 1).then(|| i + 1),
        ]
        .into_iter()
        .flatten()
    }

    /// Critical level by a best-first widest-path search; `None` if s and u are connected at no level.
    pub fn critical(&self, q: &Query, f: &[Option<i64>]) -> Option<i64> {
        f[q.u]?;
        let mut level = f[q.s]?;
        let mut seen = vec![false; f.len()];
        let mut heap = BinaryHeap::from([(level, Reverse(q.s))]);
        seen[q.s] = true;
        while let Some((v, Reverse(i))) = heap.pop() {
            level = level.min(v);
            if i == q.u {
                return Some(level);
            }
            for j in self.neighbors(i) {
                if let Some(v) = f[j]
                    && !seen[j]
                {
                    seen[j] = true;
                    heap.push((v, Reverse(j)));
                }
            }
        }
        None
    }

    /// Parents of a breadth-first search from s through defined cells with f >= level.
    fn flood(&self, q: &Query, f: &[Option<i64>], level: i64) -> Vec<Option<usize>> {
        let mut parent = vec![None; f.len()];
        if f[q.s].is_some_and(|v| v >= level) {
            parent[q.s] = Some(q.s);
            let mut queue = VecDeque::from([q.s]);
            while let Some(i) = queue.pop_front() {
                for j in self.neighbors(i) {
                    if parent[j].is_none() && f[j].is_some_and(|v| v >= level) {
                        parent[j] = Some(i);
                        queue.push_back(j);
                    }
                }
            }
        }
        parent
    }

    /// Marks for a claimed level (`None` = connected at no level). For a wrong level they cannot satisfy the AIR.
    pub fn mark(&self, q: &Query, f: &[Option<i64>], level: Option<i64>) -> Marks {
        let n = f.len();
        let mut p = vec![false; n];
        if let Some(b) = level {
            // A shortest path has no chords, so every inner cell has exactly two path neighbors.
            let parent = self.flood(q, f, b);
            if parent[q.u].is_some() {
                let mut i = q.u;
                while i != q.s {
                    p[i] = true;
                    i = parent[i].unwrap();
                }
                p[i] = true;
            }
        }
        let c: Vec<bool> = self.flood(q, f, level.map_or(i64::MIN, |b| b + 1)).iter().map(Option::is_some).collect();
        let mut w = vec![0; n];
        let mut r = vec![0; n];
        for i in 0..n {
            w[i] = (f[i].is_some() && !c[i] && (i == q.s || self.neighbors(i).any(|j| c[j]))) as i8;
            if let (Some(v), Some(b)) = (f[i], level) {
                if p[i] {
                    r[i] = v - b;
                } else if w[i] != 0 {
                    r[i] = b - v;
                }
            }
        }
        Marks { c, p, w, r }
    }
}
