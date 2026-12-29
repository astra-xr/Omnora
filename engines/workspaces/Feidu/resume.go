package main

import (
	"crypto/sha256"
	"encoding/hex"
	"io"
	"net/http"
	"slices"
	"strings"
)

// The browser hashes each fixed-size block and then hashes the ordered digests.
// Also retain the conventional whole-file SHA-256 for the download report.
func fileDigests(r io.Reader, verify bool) (string, string, error) {
	full := sha256.New()
	if !verify {
		_, e := io.Copy(full, r)
		return hex.EncodeToString(full.Sum(nil)), "", e
	}
	manifest := sha256.New()
	buf := make([]byte, 4<<20)
	for {
		n, err := io.ReadFull(r, buf)
		if n > 0 {
			full.Write(buf[:n])
			b := sha256.Sum256(buf[:n])
			manifest.Write(b[:])
		}
		if err == io.EOF || err == io.ErrUnexpectedEOF {
			break
		}
		if err != nil {
			return "", "", err
		}
	}
	return hex.EncodeToString(full.Sum(nil)), hex.EncodeToString(manifest.Sum(nil)), nil
}
func validManifest(s string) bool {
	if s == "" {
		return true
	}
	_, err := hex.DecodeString(s)
	return len(s) == 64 && err == nil && s == strings.ToLower(s)
}

type pendingFile struct {
	ID, Name, Relative string
	Size, Offset       int64
	Checked            bool
}

func resumeList(side string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		pending := make([]*part, 0, len(parts))
		for _, p := range parts {
			if p.From == side {
				pending = append(pending, p)
			}
		}
		mu.Unlock()
		out := []pendingFile{}
		for _, p := range pending {
			if !p.lock.TryLock() {
				continue
			}
			if !p.completed && !p.cancelled {
				out = append(out, pendingFile{p.ID, p.Name, p.Relative, p.Size, p.offset, p.manifest != ""})
			}
			p.lock.Unlock()
		}
		slices.SortFunc(out, func(a, b pendingFile) int { return strings.Compare(a.ID, b.ID) })
		send(w, out)
	}
}
