package host

import (
	"bytes"
	"encoding/json"
	"net/http/httptest"
	"testing"
)

func FuzzDecodeJSON(f *testing.F) {
	for _, body := range [][]byte{
		[]byte(`{"op":"ping"}`), []byte("null\r\n"), []byte("{}{}"),
		[]byte{0, 255}, bytes.Repeat([]byte("["), 1024),
		append([]byte("{}"), bytes.Repeat([]byte(" "), 1023)...),
	} {
		f.Add(body)
	}
	f.Fuzz(func(t *testing.T, body []byte) {
		const limit = 1024
		if len(body) > 4*limit {
			return
		}
		r := httptest.NewRequest("POST", "/api/test", bytes.NewReader(body))
		defer r.Body.Close()
		var raw json.RawMessage
		got := DecodeJSON(httptest.NewRecorder(), r, &raw, limit)
		want := len(body) <= limit && json.Valid(body)
		if got != want {
			t.Fatalf("envelope size %d accepted %t, want %t", len(body), got, want)
		}
	})
}
