package main

import (
	"crypto/sha256"
	"math/big"

	"github.com/consensys/gnark-crypto/ecc/bn254/fr"
	nm "github.com/consensys/gnark-crypto/ecc/bn254/fr/mimc"
)

func sha256sum(b []byte) [32]byte { return sha256.Sum256(b) }

func mimcNative(k int) *big.Int {
	h := nm.NewMiMC()
	for i := 1; i <= k; i++ {
		var e fr.Element
		e.SetUint64(uint64(i))
		b := e.Bytes()
		h.Write(b[:])
	}
	return new(big.Int).SetBytes(h.Sum(nil))
}
