package main

import (
	"container/heap"
	"math/big"

	"github.com/consensys/gnark-crypto/ecc/bn254/fr"
	np "github.com/consensys/gnark-crypto/ecc/bn254/fr/poseidon2"
	"github.com/consensys/gnark/frontend"
)

const (
	void     = -32768
	botLevel = -(int64(1) << 31) // public B when s and u are connected at no level: below every field value
)

func shift(k int) *big.Int { return new(big.Int).Lsh(big.NewInt(1), uint(k)) }

// Raster is a window of int16 layers in row-major order.
type Raster struct {
	Rows, Cols int
	Layers     [][]int16
}

// Spec is a query-time field over all layers and a pair of cells.
type Spec struct {
	W      []int64
	Offset int64
	S, U   int
}

func (r *Raster) field(q *Spec) (f []int64, def []bool) {
	n := r.Rows * r.Cols
	f, def = make([]int64, n), make([]bool, n)
	for i := range f {
		f[i], def[i] = q.Offset, true
		for l := range r.Layers {
			f[i] += q.W[l] * int64(r.Layers[l][i])
			def[i] = def[i] && r.Layers[l][i] != void
		}
	}
	return
}

func (r *Raster) each(i int, do func(j int)) {
	if i >= r.Cols {
		do(i - r.Cols)
	}
	if i < (r.Rows-1)*r.Cols {
		do(i + r.Cols)
	}
	if i%r.Cols > 0 {
		do(i - 1)
	}
	if i%r.Cols < r.Cols-1 {
		do(i + 1)
	}
}

type item struct {
	f int64
	i int
}
type maxHeap []item

func (h maxHeap) Len() int           { return len(h) }
func (h maxHeap) Less(a, b int) bool { return h[a].f > h[b].f }
func (h maxHeap) Swap(a, b int)      { h[a], h[b] = h[b], h[a] }
func (h *maxHeap) Push(x any)        { *h = append(*h, x.(item)) }
func (h *maxHeap) Pop() any          { o := *h; x := o[len(o)-1]; *h = o[:len(o)-1]; return x }

// critical returns the critical level by a best-first widest-path search, or ok = false if there is none.
func (r *Raster) critical(q *Spec, f []int64, def []bool) (b int64, ok bool) {
	if !def[q.S] || !def[q.U] {
		return 0, false
	}
	seen := make([]bool, len(f))
	h := &maxHeap{{f[q.S], q.S}}
	seen[q.S] = true
	b = f[q.S]
	for h.Len() > 0 {
		x := heap.Pop(h).(item)
		b = min(b, x.f)
		if x.i == q.U {
			return b, true
		}
		r.each(x.i, func(j int) {
			if def[j] && !seen[j] {
				seen[j] = true
				heap.Push(h, item{f[j], j})
			}
		})
	}
	return 0, false
}

// Marks are the prover's per-cell values before they are turned into field elements.
type Marks struct {
	C, P []bool
	W    []int8 // 0 or 1 from an honest prover
	R    []int64
}

// mark builds the prover's marks for a claimed level. For a wrong level the marks cannot satisfy the circuit.
func (r *Raster) mark(q *Spec, f []int64, def []bool, b int64, bot bool) *Marks {
	n := len(f)
	m := &Marks{C: make([]bool, n), P: make([]bool, n), W: make([]int8, n), R: make([]int64, n)}
	flood := func(level int64, bot bool) (prev []int) {
		prev = make([]int, n)
		for i := range prev {
			prev[i] = -1
		}
		if !def[q.S] || (!bot && f[q.S] < level) {
			return
		}
		prev[q.S] = q.S
		queue := []int{q.S}
		for len(queue) > 0 {
			i := queue[0]
			queue = queue[1:]
			r.each(i, func(j int) {
				if prev[j] < 0 && def[j] && (bot || f[j] >= level) {
					prev[j] = i
					queue = append(queue, j)
				}
			})
		}
		return
	}
	if !bot { // a shortest path has no chords, so every inner cell has exactly two path neighbors
		if prev := flood(b, false); prev[q.U] >= 0 {
			i := q.U
			for ; i != q.S; i = prev[i] {
				m.P[i] = true
			}
			m.P[i] = true
		}
	}
	for i, p := range flood(b+1, bot) {
		m.C[i] = p >= 0
	}
	for i := range f {
		touch := i == q.S
		r.each(i, func(j int) { touch = touch || m.C[j] })
		if def[i] && !m.C[i] && touch {
			m.W[i] = 1
		}
		if m.P[i] {
			m.R[i] = f[i] - b
		} else if m.W[i] != 0 {
			m.R[i] = b - f[i]
		}
	}
	return m
}

func bit(b bool) frontend.Variable {
	if b {
		return 1
	}
	return 0
}

func (q *Spec) public(b int64, bot bool) Query {
	if bot {
		b = botLevel
	}
	w := make([]frontend.Variable, len(q.W))
	for i := range w {
		w[i] = q.W[i]
	}
	return Query{W: w, Offset: q.Offset, B: b, Bot: bit(bot), S: q.S, U: q.U}
}

func newWitness(n int) Witness {
	v := func() []frontend.Variable { return make([]frontend.Variable, n) }
	return Witness{C: v(), P: v(), W: v(), R: v(), HotS: v(), HotU: v()}
}

func (m *Marks) assign(q *Spec) Witness {
	w := newWitness(len(m.C))
	for i := range m.C {
		w.C[i], w.P[i], w.W[i], w.R[i] = bit(m.C[i]), bit(m.P[i]), m.W[i], m.R[i]
		w.HotS[i], w.HotU[i] = bit(i == q.S), bit(i == q.U)
	}
	return w
}

// digest is the native twin of the sponge in HashCircuit.
func (r *Raster) digest() *big.Int {
	n := r.Rows * r.Cols
	perm := np.NewPermutation(spongeT, spongeRF, spongeRP)
	state := make([]fr.Element, spongeT)
	state[spongeT-1].SetInt64(int64(n))
	fill := 0
	for i := 0; i < n; i += packCells {
		e := new(big.Int)
		for j := 0; j < packCells && i+j < n; j++ {
			a, b := int64(r.Layers[0][i+j])+32768, int64(r.Layers[1][i+j])+32768
			v := a | b<<16
			if a != 0 && b != 0 {
				v |= 1 << 32
			}
			e.Or(e, new(big.Int).Lsh(big.NewInt(v), uint(33*j)))
		}
		var x fr.Element
		x.SetBigInt(e)
		state[fill].Add(&state[fill], &x)
		if fill++; fill == spongeT-1 || i+packCells >= n {
			if err := perm.Permutation(state); err != nil {
				panic(err)
			}
			fill = 0
		}
	}
	return state[0].BigInt(new(big.Int))
}
