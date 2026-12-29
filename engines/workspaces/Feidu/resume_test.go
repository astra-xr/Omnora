package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestDigestBoundaries(t *testing.T) {
	for _, n := range []int{0, 1, 4194304, 4194305, 8388613} {
		b := bytes.Repeat([]byte("X"), n)
		full, proof, e := fileDigests(bytes.NewReader(b), true)
		var input []byte
		for j := 0; j < n; j += 4194304 {
			h := sha256.Sum256(b[j:min(j+4194304, n)])
			input = append(input, h[:]...)
		}
		if e != nil || full != fmt.Sprintf("%x", sha256.Sum256(b)) || proof != fmt.Sprintf("%x", sha256.Sum256(input)) || !validManifest(proof) {
			t.Fatal(n)
		}
	}
}
func TestResumeGuard(t *testing.T) {
	cache = t.TempDir()
	parts = map[string]*part{}
	files = []entry{}
	m := http.NewServeMux()
	routes(m, false)
	request := func(route, body string, expected int) string {
		w := httptest.NewRecorder()
		m.ServeHTTP(w, httptest.NewRequest("POST", "/api/"+route, strings.NewReader(body)))
		if w.Code != expected {
			t.Fatal(w.Code, w.Body.String())
		}
		return w.Body.String()
	}
	_, proof, _ := fileDigests(strings.NewReader("abcdef"), true)
	var task struct{ ID string }
	json.Unmarshal([]byte(request("new", `{"name":"r","request":"req1","size":6,"manifest":"`+proof+`"}`, 200)), &task)
	repeat := request("new", `{"name":"r","request":"req1","size":6,"manifest":"`+proof+`"}`, 200)
	if !strings.Contains(repeat, task.ID) || len(parts) != 1 {
		t.Fatal("initial request duplicated", repeat)
	}
	url := "chunk?id=" + task.ID + "&offset="
	request(url+"0", "abc", 200)
	if !strings.Contains(request("unfinished", "", 200), `"Offset":3`) {
		t.Fatal("missing job")
	}
	request("new", `{"name":"r","size":6,"resume":"`+task.ID+`","manifest":"`+strings.Repeat("f", 64)+`"}`, 400)
	request(url+"3", "xyz", 400)
	if len(files) != 0 {
		t.Fatal("unverified published")
	}
	request(url+"0", "abcdef", 200)
	if len(files) != 1 || len(parts) != 0 {
		t.Fatal("recovery failed")
	}
}
