# Succinct-proof micro-benchmark (gnark Groth16)

Measures what a general-purpose succinct proof pays just to authenticate its input: proving SHA-256 over k
64-byte blocks, and MiMC (a SNARK-friendly hash) over n field elements, with gnark v0.12.0 (Groth16, BN254).

    go build -o zkbench . && ./zkbench sha 64 && ./zkbench mimc 4096

Each run prints the R1CS constraint count and the Groth16 proving time (setup excluded). The results used in the
paper are in `paper/query-time-connectivity/data/zk_microbench.json`; the paper extrapolates linearly from the
marginal cost between the two largest runs of each kind and labels those numbers as extrapolations.
