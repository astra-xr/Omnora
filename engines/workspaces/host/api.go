package host

import (
	"encoding/json"
	"io"
	"net/http"
)

// Native clients may omit browser metadata. Per-module session checks still apply.
func ValidAPIHeaders(r *http.Request, origin string) bool {
	for _, key := range []string{"Origin", "Sec-Fetch-Site", "Content-Type", "X-Session", "X-Device"} {
		if len(r.Header.Values(key)) > 1 {
			return false
		}
	}
	if value := r.Header.Get("Origin"); value != "" && value != origin {
		return false
	}
	return len(r.Header.Values("Sec-Fetch-Site")) == 0 || r.Header.Get("Sec-Fetch-Site") == "same-origin"
}

// Consume the complete envelope so trailing data cannot bypass the byte limit.
func DecodeJSON(w http.ResponseWriter, r *http.Request, dst any, max int64) bool {
	dec := json.NewDecoder(http.MaxBytesReader(w, r.Body, max))
	return dec.Decode(dst) == nil && dec.Decode(&struct{}{}) == io.EOF
}
