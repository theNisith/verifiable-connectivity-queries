package main

import (
	"errors"
	"fmt"
	"math/big"

	"github.com/consensys/gnark-crypto/ecc/bn254/fr"
	np "github.com/consensys/gnark-crypto/ecc/bn254/fr/poseidon2"
	"github.com/consensys/gnark/frontend"
)

const void = -32768

// Tree is the commitment: per level the packed bounds, and from side 4 up the digests.
type Tree struct {
	N, L int
	val  []uint64       // level 0: the two shifted values of each cell, 16 bits each
	sig  [][]uint64     // sig[l][i*side+j], l >= 1: min0 | max0<<16 | min1<<32 | max1<<48, shifted by 32768
	dig  [][]fr.Element // dig[l], l >= 2
}

// buildTree pads the raster with void and hashes it, using one worker per part.
func buildTree(rows, cols int, lay [layers][]int16, workers int) *Tree {
	t := &Tree{N: 4}
	for t.N < rows || t.N < cols {
		t.N *= 2
	}
	for 1<<t.L < t.N {
		t.L++
	}
	n := t.N
	t.val = make([]uint64, n*n)
	for r := range rows {
		for c := range cols {
			t.val[r*n+c] = uint64(int64(lay[0][r*cols+c])+32768) | uint64(int64(lay[1][r*cols+c])+32768)<<16
		}
	}
	t.sig, t.dig = make([][]uint64, t.L+1), make([][]fr.Element, t.L+1)
	for l := 1; l <= t.L; l++ {
		side := n >> l
		t.sig[l] = make([]uint64, side*side)
		if l >= 2 {
			t.dig[l] = make([]fr.Element, side*side)
		}
		done := make(chan bool)
		for w := range workers {
			go func() {
				h := newHasher()
				for i := side * w / workers; i < side*(w+1)/workers; i++ {
					for j := range side {
						var out uint64
						for k := range layers {
							mn, mx := uint64(65535), uint64(0)
							for c := range 4 {
								a, b := t.bounds(l-1, 2*i+c>>1, 2*j+c&1, k)
								mn, mx = min(mn, a), max(mx, b)
							}
							out |= mn<<(32*k) | mx<<(32*k+16)
						}
						t.sig[l][i*side+j] = out
						if l >= 2 {
							t.dig[l][i*side+j] = h.node(t, l, i, j)
						}
					}
				}
				done <- true
			}()
		}
		for range workers {
			<-done
		}
	}
	return t
}

func (t *Tree) bounds(l, i, j, k int) (uint64, uint64) {
	side := t.N >> l
	if l == 0 {
		v := t.val[i*side+j] >> (16 * k) & 0xffff
		return v, v
	}
	v := t.sig[l][i*side+j] >> (32 * k)
	return v & 0xffff, v >> 16 & 0xffff
}

// raw packs the four cells of a 2 x 2 block.
func (t *Tree) raw(i, j int) (v [4]uint64) {
	for c := range 4 {
		v[c] = t.val[(2*i+c>>1)*t.N+2*j+c&1]
	}
	return
}

func (t *Tree) digest(l, i, j int) (e fr.Element) {
	if l >= 2 {
		return t.dig[l][i*(t.N>>l)+j]
	}
	v := t.raw(i, j)
	x := new(big.Int)
	for c := 3; c >= 0; c-- {
		x.Lsh(x, 32).Or(x, new(big.Int).SetUint64(v[c]))
	}
	e.SetBigInt(x)
	return
}

func (t *Tree) root() fr.Element { return t.dig[t.L][0] }

type hasher struct{ p *np.Permutation }

func newHasher() hasher { return hasher{np.NewPermutation(hashT, hashRF, hashRP)} }

func place(l, i, j int) uint64 { return 1<<(l+2*coord) | uint64(i)<<(l+coord) | uint64(j)<<l }

func (h hasher) node(t *Tree, l, i, j int) fr.Element {
	st := make([]fr.Element, hashT)
	st[0].SetUint64(place(l, i, j))
	side := t.N >> (l - 1)
	s := func(c int) uint64 { return t.sig[l-1][(2*i+c>>1)*side+2*j+c&1] }
	for k := range 2 {
		x := new(big.Int).SetUint64(s(2*k + 1))
		x.Lsh(x, 32*layers).Or(x, new(big.Int).SetUint64(s(2*k)))
		st[1+k].SetBigInt(x)
	}
	for c := range 4 {
		st[3+c] = t.digest(l-1, 2*i+c>>1, 2*j+c&1)
	}
	st[7].SetUint64(domain)
	if err := h.p.Permutation(st); err != nil {
		panic(err)
	}
	return st[0]
}

// Spec is a field and a query. Cert lists blocks as {level, row, column}; {-1} is the exterior.
type Spec struct {
	W              [layers]int64
	Offset         int64
	SR, SC, UR, UC int
}
type Cert struct {
	B        int64
	Kind     int // 0 ring, 1 endpoint
	Corridor [][]int
	Ring     [][]int
}
type Caps struct{ Nodes, Corr, Ring int }

var (
	errSize   = errors.New("certificate exceeds the circuit size")
	errBottom = errors.New("not covered: the cells are joined at no level, or the certificate is empty")
)

func empty(n int, c Caps) *Circuit {
	return &Circuit{Nodes: make([]Node, c.Nodes), Corr: make([]Ref, c.Corr), Ring: make([]Ref, c.Ring), n: n}
}

func (q *Spec) public(root fr.Element, b int64) *Circuit {
	k := &Circuit{Root: root, Offset: q.Offset, B: b, SR: q.SR, SC: q.SC, UR: q.UR, UC: q.UC}
	for l, w := range q.W {
		k.Pos[l], k.Neg[l], k.Used[l] = max(w, 0), max(-w, 0), 0
		if w != 0 {
			k.Used[l] = 1
		}
	}
	return k
}

type rect struct{ r0, c0, r1, c1 int }

func square(b []int) rect {
	s := 1 << b[0]
	return rect{b[1] * s, b[2] * s, (b[1] + 1) * s, (b[2] + 1) * s}
}

// need reports the slots that a certificate takes.
func (t *Tree) need(c *Cert) (Caps, error) {
	if len(c.Corridor) == 0 || len(c.Ring) == 0 {
		return Caps{}, errBottom
	}
	open := map[[3]int]bool{}
	for _, b := range append(append([][]int{}, c.Corridor...), c.Ring...) {
		if b[0] < 0 {
			continue
		}
		if b[0] >= t.L {
			return Caps{}, errors.New("the root block is not supported")
		}
		for l, i, j := b[0]+1, b[1]/2, b[2]/2; l <= t.L; l, i, j = l+1, i/2, j/2 {
			if l >= 2 {
				open[[3]int{l, i, j}] = true
			}
		}
	}
	return Caps{len(open), len(c.Corridor), len(c.Ring)}, nil
}

// assign turns a block certificate into a full circuit assignment.
func (t *Tree) assign(q *Spec, c *Cert, size Caps) (*Circuit, error) {
	want, err := t.need(c)
	if err != nil {
		return nil, err
	}
	if want.Nodes > size.Nodes || want.Corr > size.Corr || want.Ring > size.Ring {
		return nil, errSize
	}
	k := q.public(t.root(), c.B)
	k.n = t.N
	slot := map[[3]int]int{{t.L, 0, 0}: 0}
	node := func(l, i, j, at int) Node {
		v := Node{Side: 1 << l, R: i << l, C: j << l, At: at}
		side := t.N >> (l - 1)
		for x := range 4 {
			a, b := 2*i+x>>1, 2*j+x&1
			v.Sig[x], v.H[x] = t.sig[l-1][a*side+b], t.digest(l-1, a, b)
		}
		return v
	}
	k.Nodes = append(k.Nodes, node(t.L, 0, 0, 0))
	// child returns the table index of block (l, i, j), opening nodes on the way down.
	var child func(l, i, j int) int
	child = func(l, i, j int) int {
		p := [3]int{l + 1, i / 2, j / 2}
		s, ok := slot[p]
		if !ok {
			at := child(p[0], p[1], p[2])
			s = len(k.Nodes)
			slot[p] = s
			k.Nodes = append(k.Nodes, node(p[0], p[1], p[2], at))
		}
		return 4*s + 2*(i&1) + j&1
	}
	ref := func(b []int) Ref {
		f := Ref{Cell: 0, I: 0, J: 0, Ext: 0, ContactR: 0, ContactC: 0, SideR: 0, RowU: 0, SideC: 0, ColU: 0, Join: 0}
		for l := range layers {
			f.Inv[l], f.Void[l] = 0, 0
		}
		l, i, j := 1, 0, 0
		if b[0] < 0 {
			f.Ext = 1
			l = t.L - 1
		} else {
			l, i, j = b[0], b[1], b[2]
			if l == 0 {
				f.Cell, f.I, f.J = 1, i&1, j&1
				l, i, j = 1, i/2, j/2
			}
		}
		f.At, f.Side, f.R, f.C = child(l, i, j), 1<<l, i<<l, j<<l
		for x := range f.V {
			f.V[x] = 0
		}
		if b[0] == 0 {
			for x, v := range t.raw(i, j) {
				for y := range layers {
					f.V[layers*x+y] = v >> (16 * y) & 0xffff
				}
			}
		} else {
			v := t.sig[l][i*(t.N>>l)+j]
			for x := range 2 * layers {
				f.V[x] = v >> (16 * x) & 0xffff
			}
		}
		return f
	}
	for i := range size.Corr {
		b := c.Corridor[min(i, len(c.Corridor)-1)]
		f := ref(b)
		for l := range layers {
			mn, _ := t.bounds(b[0], b[1], b[2], l)
			var x fr.Element
			x.SetUint64(mn)
			x.Inverse(&x)
			f.Inv[l] = x
		}
		if i > 0 {
			a, z := square(c.Corridor[min(i-1, len(c.Corridor)-1)]), square(b)
			var x fr.Element
			x.SetInt64(int64((a.r1-z.r0)*(z.r1-a.r0) + (a.c1-z.c0)*(z.c1-a.c0)))
			x.Inverse(&x)
			f.Join = x
		}
		k.Corr = append(k.Corr, f)
	}
	area := func(b []int) rect {
		if b[0] < 0 {
			return rect{0, 0, t.N, t.N}
		}
		return square(b)
	}
	bit := func(v bool) int {
		if v {
			return 1
		}
		return 0
	}
	type pt struct{ r, c int }
	pts := make([]pt, size.Ring)
	for i := range size.Ring {
		b, nx := c.Ring[min(i, len(c.Ring)-1)], c.Ring[0]
		if i+1 < size.Ring {
			nx = c.Ring[min(i+1, len(c.Ring)-1)]
		}
		f := ref(b)
		if b[0] >= 0 {
			hi, dead := q.Offset, -1
			for l, w := range q.W {
				mn, mx := t.bounds(b[0], b[1], b[2], l)
				hi += max(w, 0)*(int64(mx)-32768) - max(-w, 0)*(int64(mn)-32768)
				if w != 0 && mx == 0 {
					dead = l
				}
			}
			if dead >= 0 {
				f.Void[dead] = 1
			}
		}
		x, y := area(b), area(nx)
		p := pt{max(x.r0, y.r0), max(x.c0, y.c0)} // a corner of the common part of the closed squares
		if b[0] < 0 || nx[0] < 0 {                // a contact with the exterior lies on the border of the grid
			z := x
			if b[0] < 0 {
				z = y
			}
			switch {
			case z.r0 == 0 || z.c0 == 0:
				p = pt{z.r0, z.c0}
			case z.r1 == t.N || z.c1 == t.N:
				p = pt{z.r1, z.c1}
			}
		}
		pts[i] = p
		f.ContactR, f.ContactC = p.r, p.c
		f.SideR, f.RowU, f.SideC, f.ColU = bit(p.r > q.SR), bit(p.r > q.UR), bit(p.c > q.SC), bit(p.c > q.UC)
		k.Ring = append(k.Ring, f)
	}
	cross := 0
	for i := range size.Ring {
		if c.Ring[min(i, len(c.Ring)-1)][0] < 0 {
			continue
		}
		p, z := pts[(i+size.Ring-1)%size.Ring], pts[i]
		if (p.c > q.SC) != (p.c > q.UC) && (p.r > q.SR) != (z.r > q.SR) {
			cross++
		}
		if (z.r > q.SR) != (z.r > q.UR) && (p.c > q.UC) != (z.c > q.UC) {
			cross++
		}
	}
	first := area(c.Ring[0])
	k.End, k.AtU, k.PR, k.PC, k.Half = c.Kind, 0, first.r0, first.c0, cross/2
	if c.Kind == 1 {
		k.PR, k.PC = q.SR, q.SC
		if !(first.r0 <= q.SR && q.SR < first.r1 && first.c0 <= q.SC && q.SC < first.c1) {
			k.AtU, k.PR, k.PC = 1, q.UR, q.UC
		}
	} else if cross%2 == 0 {
		return nil, fmt.Errorf("even ring (%d crossings)", cross)
	}
	if len(k.Nodes) == 1 && size.Nodes > 1 {
		child(t.L-2, 0, 0) // open a child of the root to copy
	}
	for len(k.Nodes) < size.Nodes { // fill with copies of the first opened child of the root
		k.Nodes = append(k.Nodes, k.Nodes[1])
	}
	return k, nil
}

var _ frontend.Circuit = (*Circuit)(nil)
