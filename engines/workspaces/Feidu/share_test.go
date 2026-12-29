package main

import (
	"bytes"
	"image"
	"image/png"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
)

func TestSubset(t *testing.T) {
	list := []entry{{ID: "1"}, {ID: "2"}, {ID: "3"}}
	for _, bad := range []string{"", "4", "2,2", "2,4", "1,"} {
		if _, err := selection(list, bad); err == nil {
			t.Fatal(bad)
		}
	}
	picked, e := selection(list, "3,1")
	if e != nil || len(picked) != 2 || picked[0].ID != "1" || picked[1].ID != "3" {
		t.Fatal(picked)
	}
	for _, r := range []string{"text", "new", "remove", "cancel", "open", "exit", "approve", "share", "chunk"} {
		if allowGuest("/api/"+r, "readonly") {
			t.Fatal(r)
		}
	}
}
func TestImagePreview(t *testing.T) {
	old := files
	defer func() { files = old }()
	var b bytes.Buffer
	png.Encode(&b, image.NewRGBA(image.Rect(0, 0, 5, 6)))
	for _, data := range [][]byte{b.Bytes(), []byte("not a PNG")} {
		f := filepath.Join(t.TempDir(), "file.png")
		if err := os.WriteFile(f, data, 0600); err != nil {
			t.Fatal(err)
		}
		files = []entry{{ID: "test", Size: int64(len(data)), path: f}}
		w := httptest.NewRecorder()
		preview(w, httptest.NewRequest(http.MethodPost, "/api/preview?id=test", nil))
		if bytes.Equal(data, b.Bytes()) {
			if w.Code != 200 || !bytes.Equal(w.Body.Bytes(), data) {
				t.Fatal("preview")
			}
		} else if w.Code != 400 {
			t.Fatal("wrong type accepted")
		}
	}
}
