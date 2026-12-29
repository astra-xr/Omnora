package main

import (
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"testing"
)

func TestRecordPieces(t *testing.T) {
	m := http.NewServeMux()
	registerRecords(m, t.TempDir())
	call := func(url, body string, status int) string {
		r := httptest.NewRequest("POST", "/api/record/"+url, strings.NewReader(body))
		w := httptest.NewRecorder()
		m.ServeHTTP(w, r)
		if w.Code != status {
			t.Fatalf("%s: %d %s", url, w.Code, w.Body.String())
		}
		return strings.TrimSpace(w.Body.String())
	}
	var start struct{ ID, Path string }
	for _, mode := range []string{"normal", "unfinished", "collision", "mismatch", "empty"} {
		if e := json.Unmarshal([]byte(call("start", "", 200)), &start); e != nil {
			t.Fatal(e)
		}
		id := start.ID
		path := start.Path
		if mode == "empty" {
			call("finish", fmt.Sprintf(`{"id":"%s","size":0}`, id), 400)
			if _, e := os.Stat(path + ".part"); !os.IsNotExist(e) {
				t.Fatal("empty temp remains")
			}
			continue
		}
		head := "\x1a\x45\xdf\xa3abc"
		url := "write?id=" + id + "&offset="
		call(url+"1", "invalid", 400)
		call(url+"0", "wrong header", 400)
		call(url+"0", head, 200)
		call(url+"0", head, 200)
		call(url+"0", head[:6]+"d", 400)
		call(url+"7", "end", 200)
		if mode == "collision" {
			if e := os.WriteFile(path, []byte("do not replace"), 0600); e != nil {
				t.Fatal(e)
			}
		}
		n := 10
		if mode == "mismatch" {
			n++
		}
		data := fmt.Sprintf(`{"id":"%s","size":%d,"incomplete":%t}`, id, n, mode == "unfinished")
		if mode == "normal" {
			call("finish", data, 200)
			call("finish", data, 200)
			b, e := os.ReadFile(path)
			if e != nil || string(b) != head+"end" {
				t.Fatal("wrong final bytes")
			}
			r := httptest.NewRequest("GET", "/api/record/play?id="+id, nil)
			r.Header.Set("Range", "bytes=7-9")
			w := httptest.NewRecorder()
			m.ServeHTTP(w, r)
			if w.Code != 206 || w.Body.String() != "end" {
				t.Fatal("range error")
			}
		} else {
			call("finish", data, 400)
			b, e := os.ReadFile(path + ".part")
			if e != nil || string(b) != head+"end" {
				t.Fatal("partial lost")
			}
			if mode == "collision" {
				b, _ := os.ReadFile(path)
				if string(b) != "do not replace" {
					t.Fatal("overwritten")
				}
			} else if _, e := os.Stat(path); !os.IsNotExist(e) {
				t.Fatal("partial published")
			}
		}
	}
}
