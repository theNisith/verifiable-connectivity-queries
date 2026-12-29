package main

import (
	"math/big"
	"slices"
	"testing"

	"github.com/consensys/gnark-crypto/ecc"
	"github.com/consensys/gnark-crypto/ecc/bn254/fr"
	"github.com/consensys/gnark/backend/groth16"
	"github.com/consensys/gnark/frontend"
	"github.com/consensys/gnark/frontend/cs/r1cs"
	"github.com/consensys/gnark/test"
)

// TestForge replays the attack on the first version of this circuit, which did not range-check Sig. Two children share
// one hash input, Sig[a] + 2^64 Sig[b]. A cheating prover picks any bounds for one child and solves for the other, so
// the digest stays the same. For every child and for both roles (a corridor block that looks high, a ring block that
// looks low), the committed word must stay the same, the forged bounds must support the false level, and the circuit
// must refuse the witness. Without the range check, the circuit accepts all twelve and the prover makes twelve proofs.
func TestForge(t *testing.T) {
	const n = 8
	for child := range 4 {
		for _, role := range []string{"corridor", "endpoint", "ring"} {
			var lay [layers][]int16
			for l := range lay {
				lay[l] = make([]int16, n*n)
			}
			q := Spec{W: [2]int64{1, -1}}
			i0, j0 := 4*(child>>1), 4*(child&1) // the 4 x 4 quadrant that holds s and u
			q.SR, q.SC, q.UR, q.UC = i0, j0, i0+3, j0+3
			block := []int{2, child >> 1, child & 1}
			c := &Cert{Kind: 1}
			var forged []uint64
			set := func(f int64) { // forged bounds: layer 0 is f everywhere, layer 1 is 0
				forged = []uint64{uint64(32768 + f), uint64(32768 + f), 32768, 32768}
			}
			switch role {
			case "corridor": // all cells are 0, s and u are 5: true level 0, claimed 5
				lay[0][q.SR*n+q.SC], lay[0][q.UR*n+q.UC] = 5, 5
				c.B, c.Corridor, c.Ring = 5, [][]int{block}, [][]int{{0, q.SR, q.SC}}
				set(100)
			case "endpoint": // all cells are 0: true level 0, claimed -3 with a block of s that looks low
				c.B, c.Corridor, c.Ring = -3, [][]int{{1, q.SR / 2, q.SC / 2}, {1, q.SR/2 + 1, q.SC / 2}, {1, q.SR/2 + 1, q.SC/2 + 1}}, [][]int{block}
				set(-100)
			case "ring": // s in this quadrant, u in the next one: the forged quadrant and the exterior form a ring
				q.SR, q.SC, q.UR, q.UC = i0+1, j0+1, i0+1, 4-j0+1
				c.B, c.Corridor = -3, [][]int{{1, q.SR / 2, 0}, {1, q.SR / 2, 1}, {1, q.SR / 2, 2}}
				if child&1 == 1 {
					slices.Reverse(c.Corridor)
				}
				c.Ring = [][]int{block, {-1}}
				set(-100)
			}
			b, _ := critical(n, n, lay, &q)
			if b == c.B {
				t.Fatal("the claim is true")
			}
			tr := buildTree(n, n, lay, 1)
			size, err := tr.need(c)
			if err != nil {
				t.Fatal(err)
			}
			size.Nodes = max(size.Nodes, 2)
			k, err := tr.assign(&q, c, size)
			if err != nil {
				t.Fatal(err)
			}
			if role == "ring" { // the curve enters the quadrant at p and leaves at z, around s, and closes in the exterior
				at := func(f *Ref, r, c int) {
					bit := func(v bool) int {
						if v {
							return 1
						}
						return 0
					}
					f.ContactR, f.ContactC = r, c
					f.SideR, f.RowU, f.SideC, f.ColU = bit(r > q.SR), bit(r > q.UR), bit(c > q.SC), bit(c > q.UC)
				}
				at(&k.Ring[0], 4, 2*j0)
				at(&k.Ring[1], 2*i0, 4)
				k.End, k.Half = 0, 0
				// the exterior's slot opens a quadrant whose bounds stay as committed
				free := child ^ 2
				e, v := &k.Ring[1], tr.sig[2][free]
				e.At, e.Side, e.R, e.C = free, 4, 4*(free>>1), 4*(free&1)
				for x := range 2 * layers {
					e.V[x] = v >> (16 * x) & 0xffff
				}
			}
			word := new(big.Int)
			for x, v := range forged {
				word.Or(word, new(big.Int).Lsh(new(big.Int).SetUint64(v), uint(16*x)))
			}
			// the sibling that shares the hash input, and the committed word
			sib := child ^ 1
			low, high := min(child, sib), max(child, sib)
			var sl, sh, w, f64, sum fr.Element
			sl.SetUint64(k.Nodes[0].Sig[low].(uint64))
			sh.SetUint64(k.Nodes[0].Sig[high].(uint64))
			f64.SetBigInt(pow2(64))
			w.SetBigInt(word)
			sum.Mul(&sh, &f64).Add(&sum, &sl)
			var other fr.Element
			if child == low { // other = (sum - w) / 2^64
				other.Sub(&sum, &w)
				f64.Inverse(&f64)
				other.Mul(&other, &f64)
			} else { // other = sum - w 2^64
				other.Mul(&w, &f64)
				other.Sub(&sum, &other)
			}
			k.Nodes[0].Sig[child], k.Nodes[0].Sig[sib] = w, other
			var l0, h0, back fr.Element
			l0.SetInterface(k.Nodes[0].Sig[low])
			h0.SetInterface(k.Nodes[0].Sig[high])
			f64.SetBigInt(pow2(64))
			if back.Mul(&h0, &f64).Add(&back, &l0); !back.Equal(&sum) {
				t.Fatal("the committed word changed")
			}
			swap := func(rs []Ref, blocks [][]int) {
				for i := range rs {
					bl := blocks[min(i, len(blocks)-1)]
					if bl[0] != 2 {
						continue
					}
					for x := range rs[i].V {
						rs[i].V[x] = 0
					}
					for x, v := range forged {
						rs[i].V[x] = v
					}
					if role == "corridor" {
						for l := range layers {
							var e fr.Element
							e.SetUint64(forged[2*l])
							e.Inverse(&e)
							rs[i].Inv[l] = e
						}
					}
				}
			}
			swap(k.Corr, c.Corridor)
			swap(k.Ring, c.Ring)
			if solved(k, tr.N, size) {
				t.Fatal("forged bounds accepted: ", role, " child ", child, " true level ", b, " claimed ", c.B)
			}
			// The same witness must also fail in the real prover.
			ccs, err := frontend.Compile(ecc.BN254.ScalarField(), r1cs.NewBuilder, empty(tr.N, size))
			if err != nil {
				t.Fatal(err)
			}
			pk, _, err := groth16.Setup(ccs)
			if err != nil {
				t.Fatal(err)
			}
			wit, err := frontend.NewWitness(k, ecc.BN254.ScalarField())
			if err != nil {
				t.Fatal(err)
			}
			if _, err := groth16.Prove(ccs, pk, wit); err == nil {
				t.Fatal("a proof of a false level was made: ", role, child)
			}
			t.Log(role, child, "true", b, "claimed", c.B, "refused:", test.IsSolved(empty(tr.N, size), k, ecc.BN254.ScalarField()))
		}
	}
}
