# The full query statement in general-purpose proof systems

Proves the same statement as the paper's certificates (committed layers, a field chosen at query time, the exact
critical level of two cells) in gnark's Groth16 (`gnark/`) and in a Plonky3 STARK (`plonky3/`). `PLAN.md` fixes the
inputs, settings and measures; results are in `paper/query-time-connectivity/data/zk_comparison/`.

    cd gnark && go test . && go build -o zkgrid .                     # Go 1.26 or newer
    cd plonky3 && cargo test --release && cargo build --release       # Rust 1.90 or newer
    g++ -O2 -std=c++17 -o ../native/vcl_native ../native/vcl_native.cpp
    python run.py <out_dir> sst_20150815.i16 p90_0815.i16 <heatwave_dev_pairs.txt> gnark/zkgrid \
        plonky3/target/release/starkgrid ../native/vcl_native [job ...]
    python analyse.py <out_dir>

The two layers are rebuilt as described in `REPRODUCE_LAYERS.md`. The circuits are explained at the top of
`gnark/circuit.go` and `plonky3/src/air.rs`. They are research code for measurement and have not been audited.
