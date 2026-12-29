// Package main proves the paper's query statement with gnark's Groth16.
//
// Statement (public: weights, offset, B, bottom flag, s, u): on the committed raster, B is the critical level of
// (s, u) for the field f = offset + sum_k w_k L_k. The circuit does not search. The prover supplies
//
//	p  a set of cells in which s and u have one neighbor and every other member has two (so p joins s to u),
//	c  a set of cells that contains s (unless s itself is at most B) and does not contain u,
//	w  a mark on every defined cell outside c that touches c (or is s),
//	r  one nonnegative slack per cell: f - B on p, B - f on w (both, hence f = B, on a cell in p and w).
//
// p shows that s and u are connected at B. c and w show that they are not connected at B + 1.
package main

import (
	"github.com/consensys/gnark/constraint"
	"github.com/consensys/gnark/frontend"
	"github.com/consensys/gnark/std/permutation/poseidon2"
	"github.com/consensys/gnark/std/rangecheck"
)

const (
	slackBits = 32 // the paper's field values are exact 32-bit integers
	spongeT   = 8  // Poseidon2 width; rate 7, capacity 1
	spongeRF  = 8
	spongeRP  = 57
	packCells = 7 // (16 + 16 + 1)-bit cells per field element, two layers
)

// Query holds the public inputs shared by both designs.
type Query struct {
	W      []frontend.Variable `gnark:",public"`
	Offset frontend.Variable   `gnark:",public"`
	B      frontend.Variable   `gnark:",public"`
	Bot    frontend.Variable   `gnark:",public"` // 1 if s and u are connected at no level
	S      frontend.Variable   `gnark:",public"` // row * cols + col
	U      frontend.Variable   `gnark:",public"`
}

// Witness holds the prover's marks, one entry per cell.
type Witness struct {
	C, P, W, R, HotS, HotU []frontend.Variable
}

// rangeBase picks the limb width that minimizes the constraints of n slack checks (and, in the hash design, two
// 16-bit checks per cell), and the slack width that is a whole number of limbs.
func rangeBase(n int, values bool) (base, slack int) {
	best := 1 << 62
	for b := 6; b <= 17; b++ {
		if values && b != 8 && b != 16 {
			continue
		}
		limbs := (slackBits + b - 1) / b
		cost := n*(limbs+1) + 1<<b
		if values {
			cost += 2 * n * (16/b + 1)
		}
		if cost < best {
			best, base, slack = cost, b, b*limbs
		}
	}
	return
}

// zeroProduct returns a function that asserts a * b = 0 with one constraint. gnark's public calls (Mul, then
// AssertIsEqual) spend two, so the constraint is added directly through gnark's constraint-system interface.
func zeroProduct(api frontend.API) func(a, b frontend.Variable) {
	cs, ok := api.Compiler().(interface {
		AddBlueprint(constraint.Blueprint) constraint.BlueprintID
		AddInstruction(constraint.BlueprintID, []uint32) []uint32
		ToCanonicalVariable(frontend.Variable) frontend.CanonicalVariable
	})
	if !ok { // gnark's test engine
		return func(a, b frontend.Variable) { api.AssertIsEqual(api.Mul(a, b), 0) }
	}
	gate := &constraint.BlueprintGenericR1C{}
	id := cs.AddBlueprint(gate)
	return func(a, b frontend.Variable) {
		l := cs.ToCanonicalVariable(a).(constraint.LinearExpression)
		r := cs.ToCanonicalVariable(b).(constraint.LinearExpression)
		if len(r) > len(l) {
			l, r = r, l
		}
		var data []uint32
		gate.CompressR1C(&constraint.R1C{L: l, R: r}, &data)
		cs.AddInstruction(id, data)
	}
}

// define adds the statement for field values f and definedness bits def (constants or variables).
func define(api frontend.API, rows, cols int, q *Query, wit *Witness, f, def []frontend.Variable, base, slack int) {
	n := rows * cols
	rc := rangecheck.New(api, rangecheck.WithBaseLength(base))
	neighbors := func(v []frontend.Variable, i int) []frontend.Variable {
		out := make([]frontend.Variable, 0, 4)
		if i >= cols {
			out = append(out, v[i-cols])
		}
		if i < n-cols {
			out = append(out, v[i+cols])
		}
		if i%cols > 0 {
			out = append(out, v[i-1])
		}
		if i%cols < cols-1 {
			out = append(out, v[i+1])
		}
		return out
	}
	sum := func(first frontend.Variable, rest []frontend.Variable) frontend.Variable {
		if len(rest) == 0 {
			return first
		}
		return api.Add(first, 0, rest...)
	}
	zero := zeroProduct(api)
	for i := 0; i < n; i++ {
		c, p, w, r, hs, hu := wit.C[i], wit.P[i], wit.W[i], wit.R[i], wit.HotS[i], wit.HotU[i]
		api.AssertIsBoolean(c)
		api.AssertIsBoolean(p)
		off := api.Sub(1, q.Bot, p) // 0 iff p matches the connected flag
		// hot vectors are zero away from the endpoints; both endpoints lie on the path, and u is outside c.
		zero(hs, api.Add(api.Mul(4, api.Sub(i, q.S)), off))
		zero(hu, api.Add(api.Mul(8, api.Sub(i, q.U)), api.Mul(2, off), c))
		// path cells are defined and have two path neighbors, one at an endpoint, none if s = u.
		deg := sum(api.Add(hs, hu, -2, api.Mul(8, api.Sub(1, def[i]))), neighbors(wit.P, i))
		zero(p, deg)
		// a defined cell that touches c (or is s) is in c or marked w.
		zero(sum(hs, neighbors(wit.C, i)), api.Sub(def[i], c, w))
		// f >= B on p, f <= B on w.
		d := api.Sub(f[i], q.B)
		zero(p, api.Sub(d, r))
		zero(w, api.Add(d, r))
		rc.Check(r, slack)
	}
	api.AssertIsEqual(sum(0, wit.HotS), 1)
	api.AssertIsEqual(sum(0, wit.HotU), 1)
}

// KeyCircuit has the raster compiled into it, so the owner's one-time key generation commits the raster and no
// hash is proved per query. The verifying key takes the place of the manifest.
type KeyCircuit struct {
	Query
	Witness
	rows, cols int
	layers     [][]int16 `gnark:"-"`
}

func (k *KeyCircuit) Define(api frontend.API) error {
	n := k.rows * k.cols
	f, def := make([]frontend.Variable, n), make([]frontend.Variable, n)
	for i := range f {
		f[i], def[i] = k.Offset, 1
		for l := range k.layers {
			f[i] = api.Add(f[i], api.Mul(k.Query.W[l], int(k.layers[l][i])))
			if k.layers[l][i] == void {
				def[i] = 0
			}
		}
	}
	base, slack := rangeBase(n, false)
	define(api, k.rows, k.cols, &k.Query, &k.Witness, f, def, base, slack)
	return nil
}

// HashCircuit takes the raster as witness and proves its Poseidon2 digest, so one key serves every raster of the
// same size.
type HashCircuit struct {
	Query
	Root frontend.Variable `gnark:",public"`
	Witness
	L          [][]frontend.Variable // value + 32768, 0 if void
	Def        []frontend.Variable
	rows, cols int
}

func (h *HashCircuit) Define(api frontend.API) error {
	n := h.rows * h.cols
	base, slack := rangeBase(n, true)
	rc := rangecheck.New(api, rangecheck.WithBaseLength(base))
	f := make([]frontend.Variable, n)
	for i := range f {
		f[i] = h.Offset
		api.AssertIsBoolean(h.Def[i])
		for l := range h.L {
			rc.Check(h.L[l][i], 16)
			f[i] = api.Add(f[i], api.Mul(h.Query.W[l], api.Sub(h.L[l][i], 32768)))
		}
	}
	perm, err := poseidon2.NewPoseidon2FromParameters(api, spongeT, spongeRF, spongeRP)
	if err != nil {
		return err
	}
	state := make([]frontend.Variable, spongeT)
	for i := range state {
		state[i] = 0
	}
	state[spongeT-1] = n // length in the capacity element
	fill := 0
	for i := 0; i < n; i += packCells {
		var e frontend.Variable = 0
		for j := 0; j < packCells && i+j < n; j++ {
			at := shift(33 * j)
			e = api.Add(e, api.Mul(h.L[0][i+j], at), api.Mul(h.L[1][i+j], shift(33*j+16)), api.Mul(h.Def[i+j], shift(33*j+32)))
		}
		state[fill] = api.Add(state[fill], e)
		if fill++; fill == spongeT-1 || i+packCells >= n {
			if err := perm.Permutation(state); err != nil {
				return err
			}
			fill = 0
		}
	}
	api.AssertIsEqual(state[0], h.Root)
	define(api, h.rows, h.cols, &h.Query, &h.Witness, f, h.Def, base, slack)
	return nil
}
