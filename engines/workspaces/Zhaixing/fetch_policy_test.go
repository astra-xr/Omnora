package main

import (
	"net/http"
	"net/netip"
	"testing"
)

func TestRedirectPolicy(t *testing.T) {
	for _, addr := range []string{"::ffff:127.0.0.1", "::ffff:1.1.1.1%lan", "3fff::2", "192.88.99.1", "2001:2::1", "2001:20::2"} {
		if public(netip.MustParseAddr(addr)) {
			t.Fatal(addr)
		}
	}
	for _, target := range []string{"http://127.0.0.1/", "http://[::ffff:10.0.0.1]/", "https://example.org/"} {
		req, err := http.NewRequest("GET", target, nil)
		if err != nil {
			t.Fatal(err)
		}
		req.Header.Set("Referer", "https://example.org/?token=private")
		if (client.CheckRedirect(req, nil) == nil) != (target == "https://example.org/") || req.Header.Get("Referer") != "" {
			t.Fatal(target)
		}
	}
}
