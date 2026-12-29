package main

import (
	"bufio"
	"bytes"
	"crypto/sha256"
	"encoding/binary"
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"runtime"
	"strings"
	"time"

	"github.com/consensys/gnark-crypto/ecc"
	"github.com/consensys/gnark/backend/groth16"
	"github.com/consensys/gnark/constraint"
	"github.com/consensys/gnark/frontend"
	"github.com/consensys/gnark/frontend/cs/r1cs"
	"github.com/consensys/gnark/logger"
)

func check(err error) {
	if err != nil {
		panic(err)
	}
}

// readWindow cuts rows x cols cells at (r0, c0) from full rasters with fullCols columns.
func readWindow(paths []string, fullCols, r0, c0, rows, cols int) *Raster {
	r := &Raster{Rows: rows, Cols: cols}
	for _, p := range paths {
		raw, err := os.ReadFile(p)
		check(err)
		l := make([]int16, 0, rows*cols)
		for i := 0; i < rows; i++ {
			for j := 0; j < cols; j++ {
				l = append(l, int16(binary.LittleEndian.Uint16(raw[2*((r0+i)*fullCols+c0+j):])))
			}
		}
		r.Layers = append(r.Layers, l)
	}
	return r
}

const proofBytes = 196

// system is one design on one raster after the owner's key generation.
type system struct {
	hash bool
	ras  *Raster
	ccs  constraint.ConstraintSystem
	pk   groth16.ProvingKey
	vk   groth16.VerifyingKey
	root frontend.Variable
}

func (s *system) empty() frontend.Circuit {
	n, m := s.ras.Rows*s.ras.Cols, len(s.ras.Layers)
	q := Query{W: make([]frontend.Variable, m)}
	if !s.hash {
		return &KeyCircuit{Query: q, Witness: newWitness(n), rows: s.ras.Rows, cols: s.ras.Cols, layers: s.ras.Layers}
	}
	h := &HashCircuit{Query: q, Witness: newWitness(n), rows: s.ras.Rows, cols: s.ras.Cols, Def: make([]frontend.Variable, n)}
	for range s.ras.Layers {
		h.L = append(h.L, make([]frontend.Variable, n))
	}
	return h
}

func (s *system) compile() {
	var err error
	s.ccs, err = frontend.Compile(ecc.BN254.ScalarField(), r1cs.NewBuilder, s.empty())
	check(err)
	if s.hash {
		s.root = s.ras.digest()
	}
}

func (s *system) assignment(q *Spec, b int64, bot bool, m *Marks) frontend.Circuit {
	if !s.hash {
		return &KeyCircuit{Query: q.public(b, bot), Witness: m.assign(q)}
	}
	n := s.ras.Rows * s.ras.Cols
	h := &HashCircuit{Query: q.public(b, bot), Witness: m.assign(q), Root: s.root, Def: make([]frontend.Variable, n)}
	for i := range h.Def {
		h.Def[i] = 1
	}
	for _, l := range s.ras.Layers {
		v := make([]frontend.Variable, n)
		for i := range v {
			v[i] = int(l[i]) + 32768
			if l[i] == void {
				h.Def[i] = 0
			}
		}
		h.L = append(h.L, v)
	}
	return h
}

// prove runs everything the server does for one query: find B, build the marks, solve and prove.
func (s *system) prove(q *Spec) (proof []byte, b int64, bot bool, err error) {
	f, def := s.ras.field(q)
	b, ok := s.ras.critical(q, f, def)
	bot = !ok
	w, err := frontend.NewWitness(s.assignment(q, b, bot, s.ras.mark(q, f, def, b, bot)), ecc.BN254.ScalarField())
	if err != nil {
		return
	}
	pr, err := groth16.Prove(s.ccs, s.pk, w)
	if err != nil {
		return
	}
	var buf bytes.Buffer
	_, err = pr.WriteTo(&buf)
	return buf.Bytes(), b, bot, err
}

// verify runs everything the client does: check the domain, parse the proof, check it.
func (s *system) verify(proof []byte, q *Spec, b int64, bot bool) error {
	n := s.ras.Rows * s.ras.Cols // from the manifest
	sum := q.Offset
	if sum < 0 {
		sum = -sum
	}
	for _, w := range q.W {
		sum += 32768 * max(w, -w)
	}
	if sum >= 1<<31-2 || q.S < 0 || q.S >= n || q.U < 0 || q.U >= n || (!bot && (b <= botLevel || b >= 1<<31)) {
		return fmt.Errorf("query outside the supported domain")
	}
	// gnark allocates whatever length the proof states, so check the fixed layout first: three compressed group
	// elements (128 bytes), a 4-byte count of 1, the range-check commitment and its proof of knowledge.
	if len(proof) != proofBytes || binary.BigEndian.Uint32(proof[128:]) != 1 {
		return fmt.Errorf("malformed proof")
	}
	pr := groth16.NewProof(ecc.BN254)
	if _, err := pr.ReadFrom(bytes.NewReader(proof)); err != nil {
		return err
	}
	pub := q.public(b, bot)
	var a frontend.Circuit = &KeyCircuit{Query: pub}
	if s.hash {
		a = &HashCircuit{Query: pub, Root: s.root}
	}
	w, err := frontend.NewWitness(a, ecc.BN254.ScalarField(), frontend.PublicOnly())
	if err != nil {
		return err
	}
	return groth16.Verify(pr, s.vk, w)
}

func ms(t time.Time) float64 { return float64(time.Since(t).Microseconds()) / 1000 }

// resetPeak clears the kernel's peak counter so that key generation and proving are measured apart.
func resetPeak() {
	runtime.GC()
	_ = os.WriteFile("/proc/self/clear_refs", []byte("5"), 0)
}

func hwmMB() float64 {
	raw, err := os.ReadFile("/proc/self/status")
	check(err)
	for _, l := range strings.Split(string(raw), "\n") {
		var kb float64
		if n, _ := fmt.Sscanf(l, "VmHWM: %f kB", &kb); n == 1 {
			return kb * 1024 / 1e6
		}
	}
	panic("no VmHWM")
}

func main() {
	design := flag.String("design", "key", "key (raster in the proving key) or hash (Poseidon2 digest of the raster)")
	fullCols := flag.Int("full-cols", 3600, "columns of the full raster files")
	r0, c0 := flag.Int("r0", 0, "first row"), flag.Int("c0", 0, "first column")
	rows, cols := flag.Int("rows", 16, "window rows"), flag.Int("cols", 16, "window columns")
	pairs := flag.String("pairs", "", "file with one 'sr sc ur uc' line per query")
	w1, w2, off := flag.Int64("w1", 1, "weight 1"), flag.Int64("w2", -1, "weight 2"), flag.Int64("offset", 0, "offset")
	verifies := flag.Int("verifies", 20, "verification repetitions per proof")
	flag.Parse()
	logger.Disable()
	ras := readWindow(flag.Args(), *fullCols, *r0, *c0, *rows, *cols)
	s := &system{hash: *design == "hash", ras: ras}
	out := json.NewEncoder(os.Stdout)

	t := time.Now()
	s.compile()
	compile := ms(t)
	t = time.Now()
	var err error
	s.pk, s.vk, err = groth16.Setup(s.ccs)
	check(err)
	setup := ms(t)
	var vkb bytes.Buffer
	_, err = s.vk.WriteTo(&vkb)
	check(err)
	pkBytes := &counter{}
	_, err = s.pk.WriteTo(pkBytes)
	check(err)
	id := sha256.Sum256(vkb.Bytes())
	check(out.Encode(map[string]any{"header": true, "design": *design, "rows": *rows, "cols": *cols, "r0": *r0, "c0": *c0,
		"constraints": s.ccs.GetNbConstraints(), "compile_ms": compile, "setup_ms": setup, "pk_bytes": pkBytes.n,
		"vk_bytes": vkb.Len(), "vk_id": fmt.Sprintf("%x", id[:8]), "owner_peak_mb": hwmMB(), "threads": runtime.GOMAXPROCS(0)}))

	resetPeak()
	pf, err := os.Open(*pairs)
	check(err)
	sc := bufio.NewScanner(pf)
	for sc.Scan() {
		var a, b, c, d int
		if _, err := fmt.Sscan(sc.Text(), &a, &b, &c, &d); err != nil {
			continue
		}
		q := &Spec{W: []int64{*w1, *w2}, Offset: *off, S: a**cols + b, U: c**cols + d}
		t = time.Now()
		proof, level, bot, err := s.prove(q)
		check(err)
		prove := ms(t)
		check(s.verify(proof, q, level, bot)) // warm up
		t = time.Now()
		for i := 0; i < *verifies; i++ {
			check(s.verify(proof, q, level, bot))
		}
		ver := ms(t) / float64(*verifies)
		wrong := s.verify(proof, q, level+1, bot) == nil || s.verify(proof, q, level-1, bot) == nil
		rec := map[string]any{"s": []int{a, b}, "u": []int{c, d}, "B": level, "bytes": len(proof), "prove_ms": prove,
			"verify_ms": ver, "ok": true, "wrong_level_accepted": wrong, "peak_mb": hwmMB()}
		if bot {
			rec["B"] = nil
		}
		check(out.Encode(rec))
	}
}

type counter struct{ n int64 }

func (c *counter) Write(p []byte) (int, error) { c.n += int64(len(p)); return len(p), nil }
