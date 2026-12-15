package main

import (
	"fmt"
	"os"
	"strconv"
	"time"

	"github.com/consensys/gnark-crypto/ecc"
	"github.com/consensys/gnark/backend/groth16"
	"github.com/consensys/gnark/frontend"
	"github.com/consensys/gnark/frontend/cs/r1cs"
	"github.com/consensys/gnark/std/hash/mimc"
	"github.com/consensys/gnark/std/hash/sha2"
	"github.com/consensys/gnark/std/math/uints"
)

// SHA-256 over k 64-byte blocks (k compressions plus padding block), digest public.
type ShaCircuit struct {
	In  []uints.U8
	Out [32]uints.U8 `gnark:",public"`
}

func (c *ShaCircuit) Define(api frontend.API) error {
	h, err := sha2.New(api)
	if err != nil {
		return err
	}
	h.Write(c.In)
	d := h.Sum()
	u, _ := uints.New[uints.U32](api)
	for i := range c.Out {
		u.ByteAssertEq(d[i], c.Out[i])
	}
	return nil
}

// MiMC over n field elements (a SNARK-friendly hash), digest public.
type MimcCircuit struct {
	In  []frontend.Variable
	Out frontend.Variable `gnark:",public"`
}

func (c *MimcCircuit) Define(api frontend.API) error {
	h, err := mimc.NewMiMC(api)
	if err != nil {
		return err
	}
	h.Write(c.In...)
	api.AssertIsEqual(h.Sum(), c.Out)
	return nil
}

func run(name string, circ, wit frontend.Circuit) {
	ccs, err := frontend.Compile(ecc.BN254.ScalarField(), r1cs.NewBuilder, circ)
	if err != nil {
		panic(err)
	}
	pk, _, err := groth16.Setup(ccs)
	if err != nil {
		panic(err)
	}
	w, err := frontend.NewWitness(wit, ecc.BN254.ScalarField())
	if err != nil {
		panic(err)
	}
	t := time.Now()
	if _, err := groth16.Prove(ccs, pk, w); err != nil {
		panic(err)
	}
	fmt.Printf("{\"circuit\":\"%s\",\"constraints\":%d,\"prove_s\":%.3f}\n", name, ccs.GetNbConstraints(), time.Since(t).Seconds())
}

func main() {
	k, _ := strconv.Atoi(os.Args[2])
	switch os.Args[1] {
	case "sha":
		n := 64*k - 9 // k compressions in total including padding
		msg := make([]byte, n)
		for i := range msg {
			msg[i] = byte(i)
		}
		d := sha256sum(msg)
		c := &ShaCircuit{In: make([]uints.U8, n)}
		w := &ShaCircuit{In: uints.NewU8Array(msg)}
		copy(w.Out[:], uints.NewU8Array(d[:]))
		run(fmt.Sprintf("sha256_x%d", k), c, w)
	case "mimc":
		in := make([]frontend.Variable, k)
		for i := range in {
			in[i] = i + 1
		}
		c := &MimcCircuit{In: make([]frontend.Variable, k)}
		w := &MimcCircuit{In: in, Out: mimcNative(k)}
		run(fmt.Sprintf("mimc_x%d", k), c, w)
	}
}
