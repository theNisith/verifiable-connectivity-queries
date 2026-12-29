//! Commitment, prover and verifier around the AIR.

use p3_air::BaseAir;
use p3_batch_stark::{CommonData, ProverData, StarkInstance, num_batched_openings, prove_batch, verify_batch};
use p3_challenger::DuplexChallenger;
use p3_commit::ExtensionMmcs;
use p3_dft::Radix2DitParallel;
use p3_field::{Field, PrimeField32};
use p3_field::extension::BinomialExtensionField;
use p3_fri::{FriParameters, TwoAdicFriPcs};
use p3_koala_bear::{KoalaBear, Poseidon2KoalaBear, default_koalabear_poseidon2_16, default_koalabear_poseidon2_24};
use p3_merkle_tree::MerkleTreeMmcs;
use p3_security::fri::FriRegime;
use p3_security::grinding::GrindingSites;
use p3_security::logup::{self, LogUpAir};
use p3_security::shape::{InstanceShape, StarkAirParams};
use p3_security::stark::{conjectured_security_report, proven_security_report};
use p3_symmetric::{PaddingFreeSponge, TruncatedPermutation};
use p3_uni_stark::{OpeningShape, StarkConfig};

use crate::air::{DOMAIN, GridAir, SLACK_BITS, preprocessed, publics, trace};
use crate::grid::{Marks, Query, Raster};

type F = KoalaBear;
type EF = BinomialExtensionField<F, 4>;
type Perm16 = Poseidon2KoalaBear<16>;
type Perm24 = Poseidon2KoalaBear<24>;
type Hash = PaddingFreeSponge<Perm24, 24, 16, 8>;
type Compress = TruncatedPermutation<Perm16, 2, 8, 16>;
type Mmcs = MerkleTreeMmcs<<F as Field>::Packing, <F as Field>::Packing, Hash, Compress, 2, 8>;
type ChallengeMmcs = ExtensionMmcs<F, EF, Mmcs>;
type Pcs = TwoAdicFriPcs<F, Radix2DitParallel<F>, Mmcs, ChallengeMmcs>;
type Challenger = DuplexChallenger<F, Perm16, 16, 8>;
type Config = StarkConfig<Pcs, EF, Challenger>;

const MAX_LOG_ARITY: usize = 3;

/// FRI parameters. The rate is 2^-log_blowup.
#[derive(Clone, Copy, Debug)]
pub struct Params {
    pub log_blowup: usize,
    pub queries: usize,
    pub pow_bits: usize,
}

impl Default for Params {
    fn default() -> Self {
        Self { log_blowup: 1, queries: 90, pow_bits: 16 }
    }
}

fn config(p: Params) -> Config {
    let compress = Compress::new(default_koalabear_poseidon2_16());
    let mmcs = Mmcs::new(Hash::new(default_koalabear_poseidon2_24()), compress, 0);
    let fri = FriParameters {
        log_blowup: p.log_blowup,
        log_final_poly_len: 0,
        max_log_arity: MAX_LOG_ARITY,
        num_queries: p.queries,
        batch_proof_of_work_bits: 0,
        commit_proof_of_work_bits: 0,
        query_proof_of_work_bits: p.pow_bits,
        mmcs: ChallengeMmcs::new(mmcs.clone()),
    };
    StarkConfig::new(Pcs::new(Radix2DitParallel::default(), mmcs, fri), Challenger::new(default_koalabear_poseidon2_16()))
}

/// One raster after the owner's commitment. The verifier uses only `config`, `public_airs` (sizes, no raster) and the
/// commitment in `common()`.
pub struct System {
    pub raster: Raster,
    pub log_height: usize,
    pub limb_bits: usize,
    params: Params,
    config: Config,
    airs: [GridAir; 2],
    public_airs: [GridAir; 2],
    data: ProverData<Config>,
}

impl System {
    pub fn commit(raster: Raster, params: Params) -> Self {
        let height = raster.len().next_power_of_two();
        let log_height = height.trailing_zeros() as usize;
        // The widest limb whose table is no taller than the grid (at least 6 bits), dividing the slack width.
        let limb_bits = [15, 10, 6].into_iter().find(|&b| b <= log_height).unwrap_or(6);
        debug_assert_eq!(SLACK_BITS % limb_bits, 0);
        let config = config(params);
        let cells = |pre| GridAir::Cells { cols: raster.cols, limb_bits, pre };
        let range = GridAir::Range { limb_bits };
        let airs = [cells(Some(preprocessed(&raster, height))), range.clone()];
        let public_airs = [cells(None), range];
        let data = ProverData::from_airs_and_degrees(&config, &airs, &[log_height, limb_bits]).expect("commitment");
        Self { raster, log_height, limb_bits, params, config, airs, public_airs, data }
    }

    pub fn common(&self) -> &CommonData<Config> {
        &self.data.common
    }

    /// The owner's published digest.
    pub fn root(&self) -> String {
        let pre = self.common().preprocessed.as_ref().expect("preprocessed columns");
        pre.commitment.roots()[0].iter().map(|x| format!("{:08x}", x.as_canonical_u32())).collect()
    }

    /// Everything the server does for one query: find the level, build the marks, prove, serialize.
    pub fn prove(&self, q: &Query) -> (Option<i64>, Vec<u8>) {
        let level = self.raster.critical(q, &self.raster.field(q));
        (level, self.prove_claim(q, level))
    }

    pub fn prove_claim(&self, q: &Query, level: Option<i64>) -> Vec<u8> {
        self.prove_marks(q, level, &self.raster.mark(q, &self.raster.field(q), level))
    }

    /// Prove from given marks. Marks that do not satisfy the AIR give bytes that the verifier rejects.
    pub fn prove_marks(&self, q: &Query, level: Option<i64>, marks: &Marks) -> Vec<u8> {
        let [cells, table] = trace(&self.raster, q, marks, 1 << self.log_height, self.limb_bits);
        let instances = [
            StarkInstance { air: &self.airs[0], trace: &cells, public_values: publics(q, level) },
            StarkInstance { air: &self.airs[1], trace: &table, public_values: vec![] },
        ];
        let proof = prove_batch(&self.config, &instances, &self.data).expect("prover");
        postcard::to_allocvec(&proof).expect("serialize")
    }

    /// Everything the client does: check the query domain and the sizes, parse the proof, check it.
    pub fn verify(&self, q: &Query, level: Option<i64>, proof: &[u8]) -> Result<(), String> {
        let n = self.raster.rows * self.raster.cols; // from the manifest
        let bound = q.offset.abs() + 32768 * (q.w[0].abs() + q.w[1].abs());
        if bound >= DOMAIN || q.s >= n || q.u >= n || level.is_some_and(|b| b.abs() >= DOMAIN) {
            return Err("query outside the supported domain".into());
        }
        let proof = postcard::from_bytes(proof).map_err(|e| e.to_string())?;
        verify_batch(&self.config, &self.public_airs, &proof, &[publics(q, level), vec![]], self.common())
            .map_err(|e| format!("{e:?}"))
    }

    /// Security of the parameters in bits, (conjectured, proven), from Plonky3's own calculator. The conjectured
    /// figure uses its random-words regime; the proven one the better of the unique-decoding and Johnson regimes.
    pub fn security_bits(&self) -> (f64, f64) {
        let limbs = SLACK_BITS / self.limb_bits;
        let interactions = 3 + limbs; // before packing, so an upper bound
        let ldt = FriRegime {
            log_blowup: self.params.log_blowup,
            num_queries: self.params.queries,
            log_final_poly_len: 0,
            max_log_arity: MAX_LOG_ARITY,
            commit_pow_bits: 0,
            query_pow_bits: self.params.pow_bits,
        };
        let air = StarkAirParams { num_constraints: 64, max_constraint_degree: 3, num_quotient_chunks: 2, max_combo: 2 };
        let width = <GridAir as BaseAir<F>>::width(&self.airs[0]);
        let pre = <GridAir as BaseAir<F>>::preprocessed_width(&self.airs[0]);
        let shape = InstanceShape {
            log_trace_length: self.log_height,
            modulus_bits: 123, // floor(log2 |F|^4)
            collision_resistance: 123,
            num_batched_functions: num_batched_openings(width, true, pre, false, 2, interactions, 4, OpeningShape::new()),
        };
        let logup = LogUpAir { num_interactions: interactions, max_message_width: 3 };
        let extras: Vec<_> = logup::security_term(&logup, &shape, &GrindingSites::NONE).into_iter().collect();
        (
            conjectured_security_report(&ldt, &air, &shape, &extras, &GrindingSites::NONE).security_bits(),
            proven_security_report(&ldt, &air, &shape, &extras, &GrindingSites::NONE).security_bits(),
        )
    }
}
