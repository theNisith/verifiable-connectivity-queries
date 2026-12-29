// Package main proves, with gnark's Groth16, that a block certificate is valid.
//
// Statement (public: root, field, B, s, u): the prover knows a corridor of blocks that are high at B and join s to u,
// and an endpoint block or a closed ring of blocks that are low at B and separate them, all with bounds that belong to
// the committed quadtree. The circuit does not depend on the raster, so one key serves every raster of the same padded
// size, every field over the two layers, and every query.
//
// The commitment is the paper's min/max quadtree with another hash. A node at side >= 4 cells is one Poseidon2 call
// over its position, its four children's packed bounds, and its four children's digests. The digest of a 2 x 2 block is
// its packed cell values, so nothing is hashed below side 4.
package main

import (
	"math/big"

	"github.com/consensys/gnark/frontend"
	"github.com/consensys/gnark/std/lookup/logderivlookup"
	"github.com/consensys/gnark/std/permutation/poseidon2"
	"github.com/consensys/gnark/std/rangecheck"
)

const (
	layers = 2
	hashT  = 8 // Poseidon2 width: seven inputs and one capacity element
	hashRF = 8
	hashRP = 57
	domain = 0x56434c50 // "VCLP", in the capacity element
	coord  = 16         // bits of a coordinate, a side or a stored value
	limb   = 8
)

func pow2(k int) *big.Int { return new(big.Int).Lsh(big.NewInt(1), uint(k)) }

// Node is an opened quadtree node of side >= 4. Slot 0 is the root.
type Node struct {
	Side, R, C frontend.Variable
	Sig, H     [4]frontend.Variable // children: packed bounds and digests
	At         frontend.Variable    // 4 * parent slot + child number
}

// Ref names a block: a child of an opened node, or one cell of a 2 x 2 child.
type Ref struct {
	At          frontend.Variable
	Cell, I, J  frontend.Variable // one cell (I, J) of a 2 x 2 child?
	Side, R, C  frontend.Variable // position of the child
	V           [4 * layers]frontend.Variable
	Inv         [layers]frontend.Variable // corridor: inverse of each used layer's lower bound (void is 0)
	Void        [layers]frontend.Variable // ring: the layer that is void on the whole block, if any
	Ext         frontend.Variable         // ring: the exterior of the grid
	ContactR    frontend.Variable         // ring: a grid point shared with the next block
	ContactC    frontend.Variable
	SideR, RowU frontend.Variable // ring: is the contact below s*, below u*
	SideC, ColU frontend.Variable // ring: is the contact right of s*, right of u*
	Join        frontend.Variable // corridor: inverse that rules out a corner contact with the next block
}

type Circuit struct {
	Root       frontend.Variable         `gnark:",public"`
	Pos, Neg   [layers]frontend.Variable `gnark:",public"` // positive and negative parts of the weights
	Used       [layers]frontend.Variable `gnark:",public"`
	Offset, B  frontend.Variable         `gnark:",public"`
	SR, SC     frontend.Variable         `gnark:",public"`
	UR, UC     frontend.Variable         `gnark:",public"`
	Nodes      []Node
	Corr, Ring []Ref
	End, AtU   frontend.Variable // endpoint witness? and is the endpoint u?
	PR, PC     frontend.Variable // the endpoint (any cell of the first ring block otherwise)
	Half       frontend.Variable // (number of crossings - 1) / 2
	n          int
}

type block struct {
	side, r, c, lo, hi frontend.Variable
	min, max           [layers]frontend.Variable // shifted by 32768, void is 0
}

func (k *Circuit) Define(api frontend.API) error {
	rc := rangecheck.New(api, rangecheck.WithBaseLength(limb))
	nonneg := func(v frontend.Variable, bits int) { rc.Check(v, bits) }
	perm, err := poseidon2.NewPoseidon2FromParameters(api, hashT, hashRF, hashRP)
	if err != nil {
		return err
	}
	place := func(side, r, c frontend.Variable) frontend.Variable {
		return api.Add(api.Mul(side, pow2(2*coord)), api.Mul(r, pow2(coord)), c)
	}
	half := new(big.Int).ModInverse(big.NewInt(2), api.Compiler().Field())

	// 1. The opened nodes form a tree under the root.
	tabPos, tabSig, tabH := logderivlookup.New(api), logderivlookup.New(api), logderivlookup.New(api)
	for i := range k.Nodes {
		v := &k.Nodes[i]
		s2 := api.Mul(v.Side, half)
		for c := range 4 {
			tabPos.Insert(place(s2, api.Add(v.R, api.Mul(c>>1, s2)), api.Add(v.C, api.Mul(c&1, s2))))
			// Two packed bounds share one hash input. Without this check, a prover could change the bounds of one child and
			// let its sibling, as an arbitrary field element, absorb the difference.
			nonneg(v.Sig[c], 32*layers)
			tabSig.Insert(v.Sig[c])
			tabH.Insert(v.H[c])
		}
	}
	for i := range k.Nodes {
		v := &k.Nodes[i]
		st := []frontend.Variable{place(v.Side, v.R, v.C), api.Add(v.Sig[0], api.Mul(v.Sig[1], pow2(32*layers))),
			api.Add(v.Sig[2], api.Mul(v.Sig[3], pow2(32*layers))), v.H[0], v.H[1], v.H[2], v.H[3], domain}
		if err := perm.Permutation(st); err != nil {
			return err
		}
		if i == 0 {
			api.AssertIsEqual(v.Side, k.n)
			api.AssertIsEqual(v.R, 0)
			api.AssertIsEqual(v.C, 0)
			api.AssertIsEqual(st[0], k.Root)
			continue
		}
		nonneg(v.Side, coord)
		nonneg(v.R, coord)
		nonneg(v.C, coord)
		nonneg(api.Sub(4*i-1, v.At), coord) // the parent comes earlier, so every chain ends at the root
		api.AssertIsEqual(tabPos.Lookup(v.At)[0], place(v.Side, v.R, v.C))
		api.AssertIsEqual(tabH.Lookup(v.At)[0], st[0])
	}

	// 2. Blocks and their bounds. Stored values are shifted by 32768, so void is 0 and is the smallest value.
	open := func(f *Ref) block {
		for _, b := range []frontend.Variable{f.Cell, f.I, f.J} {
			api.AssertIsBoolean(b)
		}
		nonneg(f.Side, coord)
		nonneg(f.R, coord)
		nonneg(f.C, coord)
		api.AssertIsEqual(tabPos.Lookup(f.At)[0], place(f.Side, f.R, f.C))
		api.AssertIsEqual(api.Mul(f.Cell, api.Sub(f.Side, 2)), 0)
		var word frontend.Variable = 0
		for i, v := range f.V {
			nonneg(v, coord)
			word = api.Add(word, api.Mul(v, pow2(coord*i)))
		}
		api.AssertIsEqual(word, api.Select(f.Cell, tabH.Lookup(f.At)[0], tabSig.Lookup(f.At)[0]))
		o := block{side: api.Select(f.Cell, 1, f.Side), r: api.Add(f.R, api.Mul(f.Cell, f.I)), c: api.Add(f.C, api.Mul(f.Cell, f.J)), lo: k.Offset, hi: k.Offset}
		for l := range layers {
			cell := api.Lookup2(f.J, f.I, f.V[l], f.V[layers+l], f.V[2*layers+l], f.V[3*layers+l])
			mn, mx := api.Select(f.Cell, cell, f.V[2*l]), api.Select(f.Cell, cell, f.V[2*l+1])
			o.min[l], o.max[l] = mn, mx
			o.lo = api.Add(o.lo, api.Mul(k.Pos[l], api.Sub(mn, 32768)), api.Neg(api.Mul(k.Neg[l], api.Sub(mx, 32768))))
			o.hi = api.Add(o.hi, api.Mul(k.Pos[l], api.Sub(mx, 32768)), api.Neg(api.Mul(k.Neg[l], api.Sub(mn, 32768))))
		}
		return o
	}
	contains := func(b block, r, c frontend.Variable) {
		for _, d := range [][2]frontend.Variable{{r, b.r}, {c, b.c}} {
			nonneg(api.Sub(d[0], d[1]), coord)
			nonneg(api.Sub(api.Add(d[1], b.side), d[0], 1), coord)
		}
	}

	// 3. The corridor.
	corr := make([]block, len(k.Corr))
	for i := range k.Corr {
		f := &k.Corr[i]
		corr[i] = open(f)
		for l := range layers { // no cell of a used layer is void
			api.AssertIsEqual(api.Mul(k.Used[l], api.Sub(api.Mul(corr[i].min[l], f.Inv[l]), 1)), 0)
		}
		nonneg(api.Sub(corr[i].lo, k.B), 2*coord)
		if i == 0 {
			continue
		}
		a, b := corr[i-1], corr[i]
		d := [4]frontend.Variable{api.Sub(api.Add(a.r, a.side), b.r), api.Sub(api.Add(b.r, b.side), a.r),
			api.Sub(api.Add(a.c, a.side), b.c), api.Sub(api.Add(b.c, b.side), a.c)}
		for _, x := range d {
			nonneg(x, coord) // the closed squares meet
		}
		// ... and not only in a corner: the overlap has positive length in at least one direction
		api.AssertIsEqual(api.Mul(api.Add(api.Mul(d[0], d[1]), api.Mul(d[2], d[3])), f.Join), 1)
	}
	contains(corr[0], k.SR, k.SC)
	contains(corr[len(corr)-1], k.UR, k.UC)

	// 4. The witness. Every ring block is low at B. The ring's curve runs from contact to contact, inside each block
	// first along a column and then along a row.
	api.AssertIsBoolean(k.End)
	api.AssertIsBoolean(k.AtU)
	m := len(k.Ring)
	ring := make([]block, m)
	type point struct{ r, c, below, right, between, rows, edge frontend.Variable }
	pts := make([]point, m)
	beyond := func(bit, v, cell frontend.Variable) { // bit = 1 iff grid line v lies beyond the center of the cell
		api.AssertIsBoolean(bit)
		d := api.Sub(v, cell)
		nonneg(api.Sub(api.Mul(bit, api.Sub(api.Mul(2, d), 1)), d), coord) // d - 1 if bit, -d otherwise
	}
	for i := range k.Ring {
		f := &k.Ring[i]
		api.AssertIsBoolean(f.Ext)
		b := open(f)
		var void frontend.Variable = 0
		for l := range layers {
			api.AssertIsBoolean(f.Void[l])
			api.AssertIsEqual(api.Mul(f.Void[l], api.Sub(1, k.Used[l])), 0)
			api.AssertIsEqual(api.Mul(f.Void[l], b.max[l]), 0)
			void = api.Add(void, f.Void[l])
		}
		free := api.Add(void, f.Ext)
		api.AssertIsBoolean(free)
		nonneg(api.Mul(api.Sub(1, free), api.Sub(k.B, b.hi)), 2*coord)
		// the exterior counts as the whole grid, with contacts on its border only
		b.side, b.r, b.c = api.Select(f.Ext, k.n, b.side), api.Select(f.Ext, 0, b.r), api.Select(f.Ext, 0, b.c)
		ring[i] = b
		beyond(f.SideR, f.ContactR, k.SR)
		beyond(f.RowU, f.ContactR, k.UR)
		beyond(f.SideC, f.ContactC, k.SC)
		beyond(f.ColU, f.ContactC, k.UC)
		pts[i] = point{f.ContactR, f.ContactC, f.SideR, f.ColU, api.Xor(f.SideC, f.ColU), api.Xor(f.SideR, f.RowU),
			api.Mul(f.ContactR, api.Sub(f.ContactR, k.n), api.Mul(f.ContactC, api.Sub(f.ContactC, k.n)))}
	}
	var crossings frontend.Variable = 0
	for i := range ring {
		b, p, q := ring[i], pts[(i+m-1)%m], pts[i] // enters at p, leaves at q
		ext := k.Ring[i].Ext
		for _, x := range []point{p, q} {
			nonneg(api.Sub(x.r, b.r), coord)
			nonneg(api.Sub(api.Add(b.r, b.side), x.r), coord)
			nonneg(api.Sub(x.c, b.c), coord)
			nonneg(api.Sub(api.Add(b.c, b.side), x.c), coord)
			api.AssertIsEqual(api.Mul(ext, x.edge), 0)
		}
		// column part at p.c from p.r to q.r against the row of s*, then row part at q.r against the column of u*
		t := api.Add(api.Mul(p.between, api.Xor(p.below, q.below)), api.Mul(q.rows, api.Xor(p.right, q.right)))
		crossings = api.Add(crossings, api.Mul(api.Sub(1, ext), t))
	}
	nonneg(k.Half, coord)
	api.AssertIsEqual(api.Mul(api.Sub(1, k.End), api.Sub(crossings, api.Mul(2, k.Half), 1)), 0)
	api.AssertIsEqual(api.Mul(k.End, k.Ring[0].Ext), 0)
	api.AssertIsEqual(api.Mul(k.End, api.Sub(k.PR, api.Select(k.AtU, k.UR, k.SR))), 0)
	api.AssertIsEqual(api.Mul(k.End, api.Sub(k.PC, api.Select(k.AtU, k.UC, k.SC))), 0)
	contains(ring[0], k.PR, k.PC)
	return nil
}
