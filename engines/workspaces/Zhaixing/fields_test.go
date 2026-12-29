package main

import (
	"strings"
	"testing"
)

func TestNamedFields(t *testing.T) {
	doc := `<base href="https://example.org/posts/"><article><h2>A</h2><a href="../A">1</a><img data-src="img/a.jpg"><time datetime="2026-12-01"></time></article><article><h2>B</h2><a href="javascript:ignored()">2</a></article>`
	f := []field{{"标题", "h2", "text"}, {"文章", "a", "href"}, {"日期", "time", "datetime"}, {"封面", "img", "src"}}
	d, e := parseFields(doc, "", "article", f)
	if e != nil || len(d.Rows) != 2 || len(d.Headers) != 4 || strings.Join(d.Rows[0], "|") != "A|https://example.org/A|2026-12-01|https://example.org/posts/img/a.jpg" || strings.Join(d.Rows[1], "|") != "B|||" {
		t.Fatal(d, e)
	}
	for _, fields := range [][]field{{f[0], f[0]}, {{"", "", "text"}}, {{"X", "[", "text"}}, {{"空", "i", "src"}}, {{"X", "", "onclick"}}, make([]field, 17)} {
		if _, e := parseFields(doc, "", "article", fields); e == nil {
			t.Fatal("invalid fields accepted", fields)
		}
	}
}
