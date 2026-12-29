package main

import (
	"math/big"
	"math/rand"
	"slices"
	"testing"

	"github.com/consensys/gnark-crypto/ecc"
	"github.com/consensys/gnark/backend/groth16"
	"github.com/consensys/gnark/constraint"
	"github.com/consensys/gnark/constraint/solver"
	"github.com/consensys/gnark/frontend"
	fcs "github.com/consensys/gnark/frontend/cs"
	"github.com/consensys/gnark/logger"
)

func init() { logger.Disable() }

func randomRaster(r *rand.Rand, rows, cols, span int, voids float64) *Raster {
	g := &Raster{Rows: rows, Cols: cols}
	hole := make([]bool, rows*cols) // the hash design commits one definedness bit per cell, so voids are shared
	for i := range hole {
		hole[i] = r.Float64() < voids
	}
	for range 2 {
		l := make([]int16, rows*cols)
		for i := range l {
			l[i] = int16(r.Intn(2*span+1) - span)
			if hole[i] {
				l[i] = void
			}
		}
		g.Layers = append(g.Layers, l)
	}
	return g
}

// oracle finds the critical level by trying every threshold, independent of the prover's search.
func oracle(g *Raster, q *Spec) (int64, bool) {
	f, def := g.field(q)
	levels := slices.Clone(f)
	slices.Sort(levels)
	for k := len(levels) - 1; k >= 0; k-- {
		t := levels[k]
		on := func(i int) bool { return def[i] && f[i] >= t }
		seen := make([]bool, len(f))
		stack := []int{}
		if on(q.S) {
			stack = append(stack, q.S)
		}
		for len(stack) > 0 {
			i := stack[len(stack)-1]
			stack = stack[:len(stack)-1]
			if !seen[i] {
				seen[i] = true
				g.each(i, func(j int) {
					if on(j) {
						stack = append(stack, j)
					}
				})
			}
		}
		if seen[q.U] {
			return t, true
		}
	}
	return 0, false
}

func randomSpec(r *rand.Rand, n int) *Spec {
	return &Spec{W: []int64{int64(r.Intn(7) - 3), int64(r.Intn(7) - 3)}, Offset: int64(r.Intn(41) - 20), S: r.Intn(n), U: r.Intn(n)}
}

// satisfied checks every constraint of the compiled system. The Groth16 commitment challenge, which the prover
// derives from the witness, is replaced by a fixed random value.
func satisfied(s *system, a frontend.Circuit) bool {
	w, err := frontend.NewWitness(a, ecc.BN254.ScalarField())
	check(err)
	var opts []solver.Option
	for range s.ccs.GetCommitments().(constraint.Groth16Commitments) {
		opts = append(opts, solver.OverrideHint(solver.GetHintID(fcs.Bsb22CommitmentComputePlaceholder), func(_ *big.Int, _, out []*big.Int) error {
			out[0].SetString("173529481230981237098123749817234981723498712349871234", 10)
			return nil
		}))
	}
	_, err = s.ccs.Solve(w, opts...)
	return err == nil
}

func TestRightAndWrongLevels(t *testing.T) {
	for _, hash := range []bool{false, true} {
		r := rand.New(rand.NewSource(1))
		bottoms, same := 0, 0
		for range 120 {
			rows, cols, voids := 1+r.Intn(12), 2+r.Intn(11), 0.0
			if r.Intn(2) == 0 {
				voids = 0.25
			}
			s := &system{hash: hash, ras: randomRaster(r, rows, cols, 6, voids)}
			s.compile()
			for range 4 {
				q := randomSpec(r, rows*cols)
				f, def := s.ras.field(q)
				b, ok := s.ras.critical(q, f, def)
				if ob, ook := oracle(s.ras, q); ob != b || ook != ok {
					t.Fatalf("level %d %v, oracle %d %v", b, ok, ob, ook)
				}
				if !ok {
					bottoms++
				}
				if q.S == q.U {
					same++
				}
				honest := s.ras.mark(q, f, def, b, !ok)
				if !satisfied(s, s.assignment(q, b, !ok, honest)) {
					t.Fatal("right level rejected")
				}
				for _, d := range []int64{-40, -1, 0, 1, 40} {
					for _, bot := range []bool{false, true} {
						if bot == !ok && (bot || d == 0) {
							continue
						}
						if satisfied(s, s.assignment(q, b+d, bot, honest)) ||
							satisfied(s, s.assignment(q, b+d, bot, s.ras.mark(q, f, def, b+d, bot))) {
							t.Fatalf("wrong level accepted: %d%+d bot=%v", b, d, bot)
						}
					}
				}
			}
		}
		if bottoms < 20 || same < 5 {
			t.Fatal("too few special cases", bottoms, same)
		}
	}
}

// On 2 x 2 and 2 x 3 grids, try every choice of the sets p and c. The other marks are then forced (w and r) or
// fixed by s and u, so no witness is left out.
func TestNoWitnessForWrongLevel(t *testing.T) {
	r := rand.New(rand.NewSource(2))
	tried := 0
	for _, shape := range [][2]int{{2, 20}, {3, 4}} {
		for range shape[1] {
			s := &system{ras: randomRaster(r, 2, shape[0], 2, 0.15)}
			s.compile()
			n := 2 * shape[0]
			q := randomSpec(r, n)
			q.W = []int64{1, -1}
			f, def := s.ras.field(q)
			b, ok := oracle(s.ras, q)
			if !ok {
				b = q.Offset
			}
			for _, claim := range []struct {
				b   int64
				bot bool
			}{{b - 1, false}, {b, false}, {b + 1, false}, {botLevel, true}} {
				accepted := 0
				for x := 0; x < 1<<(2*n); x++ {
					m := &Marks{C: make([]bool, n), P: make([]bool, n), W: make([]int8, n), R: make([]int64, n)}
					for i := range n {
						m.P[i], m.C[i] = x>>i&1 == 1, x>>(n+i)&1 == 1
					}
					for i := range n {
						touch := i == q.S
						s.ras.each(i, func(j int) { touch = touch || m.C[j] })
						if touch && def[i] {
							m.W[i]++
						}
						if touch && m.C[i] {
							m.W[i]--
						}
						if m.P[i] {
							m.R[i] = f[i] - claim.b
						} else if m.W[i] != 0 {
							m.R[i] = claim.b - f[i]
						}
					}
					if satisfied(s, s.assignment(q, claim.b, claim.bot, m)) {
						accepted++
					}
					tried++
				}
				if right := claim.bot == !ok && (claim.bot || claim.b == b); right != (accepted > 0) {
					t.Fatalf("claim %+v, level %d %v: %d witnesses accepted", claim, b, ok, accepted)
				}
			}
		}
	}
	t.Logf("%d witnesses tried", tried)
}

func TestGroth16RejectsAlteredInputs(t *testing.T) {
	for _, hash := range []bool{false, true} {
		r := rand.New(rand.NewSource(3))
		s := &system{hash: hash, ras: randomRaster(r, 8, 8, 300, 0.05)}
		s.compile()
		var err error
		s.pk, s.vk, err = groth16.Setup(s.ccs)
		check(err)
		q := &Spec{W: []int64{1, -1}, Offset: 7, S: 3, U: 60}
		proof, b, bot, err := s.prove(q)
		check(err)
		check(s.verify(proof, q, b, bot))
		for range 300 {
			bad := slices.Clone(proof)
			bad[r.Intn(len(bad))] ^= 1 << r.Intn(8)
			if s.verify(bad, q, b, bot) == nil {
				t.Fatal("altered proof accepted")
			}
		}
		for _, o := range []*Spec{{W: []int64{1, -2}, Offset: 7, S: 3, U: 60}, {W: q.W, Offset: 8, S: 3, U: 60}, {W: q.W, Offset: 7, S: 4, U: 60}, {W: q.W, Offset: 7, S: 60, U: 3}} {
			if s.verify(proof, o, b, bot) == nil {
				t.Fatal("proof accepted for another query")
			}
		}
		if s.verify(proof, q, b+1, bot) == nil || s.verify(proof, q, b-1, bot) == nil {
			t.Fatal("wrong level accepted")
		}
		if hash { // the same key serves another raster, but the root differs
			other := randomRaster(r, 8, 8, 300, 0.05)
			s.root = other.digest()
			if s.verify(proof, q, b, bot) == nil {
				t.Fatal("proof accepted for another raster")
			}
		}
	}
}
