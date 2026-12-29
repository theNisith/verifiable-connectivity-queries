package main

import (
	"bufio"
	"bytes"
	"encoding/binary"
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"time"

	"github.com/consensys/gnark-crypto/ecc"
	"github.com/consensys/gnark-crypto/ecc/bn254/fr"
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

func ms(t time.Time) float64 { return float64(time.Since(t).Microseconds()) / 1000 }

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

type counter struct{ n int64 }

func (c *counter) Write(p []byte) (int, error) { c.n += int64(len(p)); return len(p), nil }

const proofBytes = 196 // three compressed group elements, a count of 1, the range-check commitment and its proof

// keys is one circuit size after the trusted setup.
type keys struct {
	cap Caps
	ccs constraint.ConstraintSystem
	pk  groth16.ProvingKey
	vk  groth16.VerifyingKey
}

func setup(n int, c Caps, out *json.Encoder) *keys {
	k := &keys{cap: c}
	var err error
	t := time.Now()
	k.ccs, err = frontend.Compile(ecc.BN254.ScalarField(), r1cs.NewBuilder, empty(n, c))
	check(err)
	compile := ms(t)
	t = time.Now()
	k.pk, k.vk, err = groth16.Setup(k.ccs)
	check(err)
	took := ms(t)
	pk, vk := &counter{}, &counter{}
	_, err = k.pk.WriteTo(pk)
	check(err)
	_, err = k.vk.WriteTo(vk)
	check(err)
	check(out.Encode(map[string]any{"setup": true, "nodes": c.Nodes, "corridor": c.Corr, "ring": c.Ring, "constraints": k.ccs.GetNbConstraints(),
		"compile_ms": compile, "setup_ms": took, "pk_bytes": pk.n, "vk_bytes": vk.n}))
	return k
}

// verify is the client: the domain check, the fixed proof layout, and the pairing check.
func (k *keys) verify(proof []byte, rows, cols int, q *Spec, root fr.Element, b int64) error {
	sum := max(q.Offset, -q.Offset)
	for _, w := range q.W {
		sum += 32768 * max(w, -w)
	}
	in := func(r, c int) bool { return r >= 0 && r < rows && c >= 0 && c < cols }
	if sum >= 1<<31-2 || !in(q.SR, q.SC) || !in(q.UR, q.UC) || b < -(1<<31) || b >= 1<<31 {
		return fmt.Errorf("query outside the supported domain")
	}
	if len(proof) != proofBytes || binary.BigEndian.Uint32(proof[128:]) != 1 {
		return fmt.Errorf("malformed proof")
	}
	pr := groth16.NewProof(ecc.BN254)
	if _, err := pr.ReadFrom(bytes.NewReader(proof)); err != nil {
		return err
	}
	w, err := frontend.NewWitness(q.public(root, b), ecc.BN254.ScalarField(), frontend.PublicOnly())
	if err != nil {
		return err
	}
	return groth16.Verify(pr, k.vk, w)
}

func main() {
	rows, cols := flag.Int("rows", 1799, "rows"), flag.Int("cols", 3600, "columns")
	pairs := flag.String("pairs", "", "file with one 'sr sc ur uc' line per query")
	dumps := flag.String("dumps", "", "folder with the block lists 1.json, 2.json, ... of the native engine (VCL_DUMP)")
	sizes := flag.String("sizes", "", "circuit sizes as nodes,corridor,ring;...")
	w1, w2, off := flag.Int64("w1", 1, "weight 1"), flag.Int64("w2", -1, "weight 2"), flag.Int64("offset", 0, "offset")
	verifies := flag.Int("verifies", 20, "verification repetitions per proof")
	flag.Parse()
	logger.Disable()
	out := json.NewEncoder(os.Stdout)
	var lay [layers][]int16
	for l := range lay {
		raw, err := os.ReadFile(flag.Arg(l))
		check(err)
		lay[l] = make([]int16, len(raw)/2)
		for i := range lay[l] {
			lay[l][i] = int16(binary.LittleEndian.Uint16(raw[2*i:]))
		}
	}
	t := time.Now()
	tree := buildTree(*rows, *cols, lay, runtime.GOMAXPROCS(0))
	nodes := 0
	for _, d := range tree.dig {
		nodes += len(d)
	}
	root := tree.root()
	check(out.Encode(map[string]any{"header": true, "rows": *rows, "cols": *cols, "side": tree.N, "threads": runtime.GOMAXPROCS(0),
		"owner_ms": ms(t), "digests": nodes, "root": root.String()}))
	var ks []*keys
	for _, s := range strings.Split(*sizes, ";") {
		var c Caps
		_, err := fmt.Sscanf(s, "%d,%d,%d", &c.Nodes, &c.Corr, &c.Ring)
		check(err)
		ks = append(ks, setup(tree.N, c, out))
	}
	if *pairs == "" {
		return
	}
	pf, err := os.Open(*pairs)
	check(err)
	sc := bufio.NewScanner(pf)
	for i := 1; sc.Scan(); i++ {
		q := &Spec{W: [layers]int64{*w1, *w2}, Offset: *off}
		_, err := fmt.Sscan(sc.Text(), &q.SR, &q.SC, &q.UR, &q.UC)
		check(err)
		raw, err := os.ReadFile(filepath.Join(*dumps, fmt.Sprintf("%d.json", i)))
		check(err)
		c := &Cert{}
		check(json.Unmarshal(raw, c))
		rec := map[string]any{"i": i, "B": c.B, "kind": c.Kind, "s": []int{q.SR, q.SC}, "u": []int{q.UR, q.UC}}
		t = time.Now()
		need, err := tree.need(c)
		var k *keys
		for _, x := range ks {
			if err == nil && need.Nodes <= x.cap.Nodes && need.Corr <= x.cap.Corr && need.Ring <= x.cap.Ring {
				k = x
				break
			}
		}
		rec["need"] = []int{need.Nodes, need.Corr, need.Ring}
		if k == nil {
			if err == nil {
				err = errSize
			}
			rec["error"] = err.Error()
			check(out.Encode(rec))
			continue
		}
		full, err := tree.assign(q, c, k.cap)
		check(err)
		w, err := frontend.NewWitness(full, ecc.BN254.ScalarField())
		check(err)
		pr, err := groth16.Prove(k.ccs, k.pk, w)
		check(err)
		var buf bytes.Buffer
		_, err = pr.WriteTo(&buf)
		check(err)
		rec["prove_ms"] = ms(t)
		proof := buf.Bytes()
		check(k.verify(proof, *rows, *cols, q, root, c.B))
		t = time.Now()
		for range *verifies {
			check(k.verify(proof, *rows, *cols, q, root, c.B))
		}
		rec["verify_ms"] = ms(t) / float64(*verifies)
		other := *q
		other.W[1]--
		var bad fr.Element
		bad.SetOne()
		bad.Add(&bad, &root)
		rec["wrong_accepted"] = k.verify(proof, *rows, *cols, q, root, c.B+1) == nil || k.verify(proof, *rows, *cols, q, root, c.B-1) == nil ||
			k.verify(proof, *rows, *cols, &other, root, c.B) == nil || k.verify(proof, *rows, *cols, q, bad, c.B) == nil
		rec["bytes"], rec["constraints"], rec["ok"], rec["peak_mb"] = len(proof), k.ccs.GetNbConstraints(), true, hwmMB()
		check(out.Encode(rec))
	}
}
