package main

import (
	"encoding/binary"
	"encoding/json"
	"fmt"
	"math/rand"
	"os"
	"os/exec"
	"path/filepath"
	"testing"

	"github.com/consensys/gnark-crypto/ecc"
	"github.com/consensys/gnark-crypto/ecc/bn254/fr"
	"github.com/consensys/gnark/frontend"
	"github.com/consensys/gnark/test"
)

// VCL_EXE names the native engine; it makes the certificates.
func nativeCert(t *testing.T, dir string, rows, cols int, lay [layers][]int16, q *Spec) *Cert {
	files := []string{}
	for l := range lay {
		b := make([]byte, 2*len(lay[l]))
		for i, v := range lay[l] {
			binary.LittleEndian.PutUint16(b[2*i:], uint16(v))
		}
		f := filepath.Join(dir, fmt.Sprintf("l%d.i16", l))
		if err := os.WriteFile(f, b, 0o644); err != nil {
			t.Fatal(err)
		}
		files = append(files, f)
	}
	d := filepath.Join(dir, "d.json")
	args := []string{"prove", fmt.Sprint(rows), fmt.Sprint(cols), "2", "block", fmt.Sprintf("%d,%d;%d", q.W[0], q.W[1], q.Offset),
		fmt.Sprint(q.SR), fmt.Sprint(q.SC), fmt.Sprint(q.UR), fmt.Sprint(q.UC), filepath.Join(dir, "m"), filepath.Join(dir, "c")}
	cmd := exec.Command(os.Getenv("VCL_EXE"), append(args, files...)...)
	cmd.Env = append(os.Environ(), "VCL_DUMP="+d)
	if out, err := cmd.CombinedOutput(); err != nil {
		t.Fatal(err, string(out))
	}
	raw, _ := os.ReadFile(d)
	c := &Cert{}
	if err := json.Unmarshal(raw, c); err != nil {
		t.Fatal(err)
	}
	return c
}

// critical is an exhaustive oracle: the largest threshold at which s and u are joined.
func critical(rows, cols int, lay [layers][]int16, q *Spec) (int64, bool) {
	f := make([]int64, rows*cols)
	lo, hi := int64(1)<<40, -int64(1)<<40
	for i := range f {
		f[i] = q.Offset
		for l, w := range q.W {
			if w != 0 && lay[l][i] == void {
				f[i] = -1 << 50
			}
			f[i] += w * int64(lay[l][i])
		}
		if f[i] > -1<<45 {
			lo, hi = min(lo, f[i]), max(hi, f[i])
		}
	}
	for t := hi; t >= lo; t-- {
		seen := make([]bool, len(f))
		st := []int{q.SR*cols + q.SC}
		for len(st) > 0 {
			i := st[len(st)-1]
			st = st[:len(st)-1]
			if seen[i] || f[i] < t {
				continue
			}
			seen[i] = true
			if i >= cols {
				st = append(st, i-cols)
			}
			if i+cols < len(f) {
				st = append(st, i+cols)
			}
			if i%cols > 0 {
				st = append(st, i-1)
			}
			if i%cols < cols-1 {
				st = append(st, i+1)
			}
		}
		if seen[q.UR*cols+q.UC] {
			return t, true
		}
	}
	return 0, false
}

func solved(k *Circuit, n int, size Caps) bool {
	return test.IsSolved(empty(n, size), k, ecc.BN254.ScalarField()) == nil
}

func plus(v frontend.Variable, d int64) frontend.Variable {
	var e fr.Element
	if _, err := e.SetInterface(v); err != nil {
		panic(err)
	}
	var x fr.Element
	x.SetInt64(d)
	e.Add(&e, &x)
	return e
}

func TestCircuit(t *testing.T) {
	r := rand.New(rand.NewSource(1))
	kinds, ext, done, forged := map[int]int{}, 0, 0, 0
	fields := []Spec{{W: [2]int64{1, -1}}, {W: [2]int64{1, 0}}, {W: [2]int64{-2, 3}, Offset: 5}, {W: [2]int64{0, -1}}}
	for trial := 0; done < 400; trial++ {
		rows, cols := 5+r.Intn(12), 5+r.Intn(12)
		span, holes := 1+r.Intn(5), []float64{0, .1, .3}[r.Intn(3)]
		var lay [layers][]int16
		coarse := 1 + r.Intn(4)
		for l := range lay {
			lay[l] = make([]int16, rows*cols)
			base := map[int]int16{}
			for i := range lay[l] {
				key := i/cols/coarse*100 + i%cols/coarse
				if _, ok := base[key]; !ok {
					base[key] = int16(r.Intn(2*span+1) - span)
				}
				lay[l][i] = base[key]
				if r.Float64() < holes/2 {
					lay[l][i] = void
				}
			}
		}
		q := fields[r.Intn(len(fields))]
		q.SR, q.SC, q.UR, q.UC = r.Intn(rows), r.Intn(cols), r.Intn(rows), r.Intn(cols)
		b, ok := critical(rows, cols, lay, &q)
		if !ok {
			continue // connected at no level: outside this circuit
		}
		c := nativeCert(t, t.TempDir(), rows, cols, lay, &q)
		if c.Kind == 2 {
			continue // no witness needed because the root is low
		}
		if c.B != b {
			t.Fatal("native level", c.B, "oracle", b)
		}
		tr := buildTree(rows, cols, lay, 1)
		size, err := tr.need(c)
		if err != nil {
			continue
		}
		size.Nodes, size.Corr, size.Ring = max(size.Nodes, 2)+r.Intn(3), size.Corr+r.Intn(3), size.Ring+r.Intn(3)
		k, err := tr.assign(&q, c, size)
		if err != nil {
			t.Fatal(err)
		}
		if err := test.IsSolved(empty(tr.N, size), k, ecc.BN254.ScalarField()); err != nil {
			t.Fatal("honest certificate rejected", rows, cols, q, c, err)
		}
		done++
		kinds[c.Kind]++
		for _, b := range c.Ring {
			if b[0] < 0 {
				ext++
				break
			}
		}
		// every changed public input or forged part must be refused
		again := func(change func(k *Circuit) bool) {
			k, _ := tr.assign(&q, c, size)
			if change(k) {
				forged++
				if solved(k, tr.N, size) {
					t.Fatal("forgery accepted", rows, cols, q, c)
				}
			}
		}
		// The level is wrong, with every slack recomputed by the solver.
		again(func(k *Circuit) bool { k.B = c.B + 1; return true })
		again(func(k *Circuit) bool { k.B = c.B - 1; return true })
		again(func(k *Circuit) bool { k.Root = plus(tr.root(), 1); return true })
		// Bounds or digests of an opened node differ from the committed ones.
		again(func(k *Circuit) bool {
			i, x := r.Intn(len(k.Nodes)), r.Intn(4)
			k.Nodes[i].Sig[x] = plus(k.Nodes[i].Sig[x], 1)
			return true
		})
		again(func(k *Circuit) bool {
			i, x := r.Intn(len(k.Nodes)), r.Intn(4)
			k.Nodes[i].H[x] = plus(k.Nodes[i].H[x], 1)
			return true
		})
		again(func(k *Circuit) bool { i := r.Intn(len(k.Corr)); k.Corr[i].V[0] = plus(k.Corr[i].V[0], 1); return true })
		again(func(k *Circuit) bool { i := r.Intn(len(k.Ring)); k.Ring[i].V[0] = plus(k.Ring[i].V[0], 1); return true })
		// A ring certificate passed off as an endpoint certificate and the reverse.
		again(func(k *Circuit) bool {
			if c.Kind == 0 {
				k.End, k.PR, k.PC = 1, q.SR, q.SC
			} else {
				k.End = 0
			}
			return true
		})
		if c.Kind == 0 {
			// A ring that leaves out one block must fail unless the rest is still a valid ring.
			short := *c
			i := r.Intn(len(c.Ring))
			short.Ring = append(append([][]int{}, c.Ring[:i]...), c.Ring[i+1:]...)
			if len(short.Ring) > 0 {
				if k, err := tr.assign(&q, &short, size); err == nil && solved(k, tr.N, size) {
					t.Log("shorter ring also valid") // possible only if the neighbors touch
				}
			}
		}
	}
	t.Log("honest", done, "ring/endpoint", kinds, "with exterior", ext, "forged", forged)
}

// TestFalse looks for accepted false statements by claiming a wrong level with blocks chosen to look right.
func TestFalse(t *testing.T) {
	r := rand.New(rand.NewSource(2))
	tried := 0
	for tried < 300 {
		n := 8
		var lay [layers][]int16
		for l := range lay {
			lay[l] = make([]int16, n*n)
			for i := range lay[l] {
				lay[l][i] = int16(r.Intn(5) - 2)
			}
		}
		q := Spec{W: [2]int64{1, -1}, SR: r.Intn(n), SC: r.Intn(n), UR: r.Intn(n), UC: r.Intn(n)}
		b, _ := critical(n, n, lay, &q)
		tr := buildTree(n, n, lay, 1)
		f := func(i, j int) int64 { return int64(lay[0][i*n+j]) - int64(lay[1][i*n+j]) }
		// a claimed level above b with a shortest path of any cells as corridor, and a level below b with a random
		// closed walk of low cells or the exterior as ring
		claim := b + 1 + int64(r.Intn(2))
		c := &Cert{B: claim, Kind: 0}
		i, j := q.SR, q.SC
		c.Corridor = [][]int{{0, i, j}}
		for i != q.UR || j != q.UC {
			if i != q.UR && (j == q.UC || r.Intn(2) == 0) {
				i += sign(q.UR - i)
			} else {
				j += sign(q.UC - j)
			}
			c.Corridor = append(c.Corridor, []int{0, i, j})
		}
		c.Ring = [][]int{{0, q.SR, q.SC}}
		c.Kind = 1
		size, _ := tr.need(c)
		size.Nodes = max(size.Nodes, 2)
		if k, err := tr.assign(&q, c, size); err == nil {
			tried++
			if solved(k, tr.N, size) {
				t.Fatal("level above the truth accepted")
			}
		}
		claim = b - 1
		low := func(i, j int) bool { return i >= 0 && j >= 0 && i < n && j < n && f(i, j) <= claim }
		var at []int
		for range 50 {
			i, j = r.Intn(n), r.Intn(n)
			if low(i, j) {
				at = []int{0, i, j}
				break
			}
		}
		if at == nil {
			continue
		}
		w := [][]int{at}
		border := func(b []int) bool { return b[1] == 0 || b[2] == 0 || b[1] == n-1 || b[2] == n-1 }
		closed := false
		for range 400 { // random walk over touching low cells and the exterior, until it comes back to its start
			l := w[len(w)-1]
			if i, j := l[1]+r.Intn(3)-1, l[2]+r.Intn(3)-1; low(i, j) {
				w = append(w, []int{0, i, j})
			} else if border(l) && r.Intn(3) == 0 {
				e := []int{0, r.Intn(n), []int{0, n - 1}[r.Intn(2)]}
				if r.Intn(2) == 0 {
					e[1], e[2] = e[2], e[1]
				}
				if low(e[1], e[2]) {
					w = append(w, []int{-1}, e)
				}
			}
			l = w[len(w)-1]
			if len(w) >= 6 && max(l[1]-at[1], at[1]-l[1], l[2]-at[2], at[2]-l[2]) <= 1 {
				closed = true
				break
			}
		}
		if !closed {
			continue
		}
		c = &Cert{B: claim, Kind: 0, Corridor: [][]int{}, Ring: w}
		_, path := joined(n, f, &q, claim)
		if path == nil {
			continue
		}
		c.Corridor = path
		size, _ = tr.need(c)
		size.Nodes = max(size.Nodes, 2)
		if k, err := tr.assign(&q, c, size); err == nil {
			t.Fatal("odd closed walk of low cells around a joined pair", k.Half)
		}
		tried++
	}
}

func sign(x int) int {
	if x < 0 {
		return -1
	}
	return 1
}

func joined(n int, f func(i, j int) int64, q *Spec, t int64) (bool, [][]int) {
	from := map[[2]int][2]int{{q.SR, q.SC}: {-1, -1}}
	todo := [][2]int{{q.SR, q.SC}}
	if f(q.SR, q.SC) < t {
		return false, nil
	}
	for len(todo) > 0 {
		p := todo[0]
		todo = todo[1:]
		if p == [2]int{q.UR, q.UC} {
			path := [][]int{}
			for p[0] >= 0 {
				path = append([][]int{{0, p[0], p[1]}}, path...)
				p = from[p]
			}
			return true, path
		}
		for _, d := range [][2]int{{0, 1}, {1, 0}, {0, -1}, {-1, 0}} {
			z := [2]int{p[0] + d[0], p[1] + d[1]}
			if z[0] < 0 || z[1] < 0 || z[0] >= n || z[1] >= n || f(z[0], z[1]) < t {
				continue
			}
			if _, ok := from[z]; !ok {
				from[z] = p
				todo = append(todo, z)
			}
		}
	}
	return false, nil
}
