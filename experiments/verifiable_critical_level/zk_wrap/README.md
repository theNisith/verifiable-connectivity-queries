# A Groth16 proof that a certificate is valid

Turns a block certificate of `native/vcl_native` into a Groth16 proof of 196 bytes (gnark, BN254). The public inputs are the
root of a Poseidon2 min/max quadtree, the field, B, s, and u. The circuit is explained at the top of `circuit.go` and in Section S8 of
the supplementary results. The plan of the timed runs is `preregistration/succinct_certificates_2026.md`, and the results are in
`paper/query-time-connectivity/data/succinct/`. This is research code for measurement. It has not been audited, and the
keys are generated on the spot, not by a ceremony.

    VCL_EXE=../native/vcl_native go test -v .            # Go 1.26 or newer; 400 certificates, 3,200 changed inputs, and the replayed attack of forge_test.go
    go build -o zkwrap .
    VCL_DUMP=dumps ../native/vcl_native bench 1799 3600 3 block 1,-1 pairs.txt sst.i16 p90.i16 > bench.jsonl    # writes the block lists
    ./zkwrap -pairs pairs.txt -dumps dumps -sizes "96,80,2;224,128,136;448,256,160" sst.i16 p90.i16 > wrap.jsonl

`GOMAXPROCS` sets the number of cores. Not covered: queries with B = bottom, masks, more than two layers.
