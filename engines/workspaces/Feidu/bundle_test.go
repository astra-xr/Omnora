package main

import (
	"reflect"
	"testing"
)

func TestBundleMixedPaths(t *testing.T) {
	items := []entry{{Relative: "照片"}, {Relative: "照片/a.jpg"}, {Relative: "照片/A.jpg"}, {Relative: "Feidu-report.txt/list"}, {Relative: "Feidu-report.txt"}, {Relative: "foo/a"}, {Relative: "FOO/a"}, {Relative: "FOO/b"}}
	got := bundleNames(items)
	want := []string{"照片 (2)", "照片/a.jpg", "照片/A (2).jpg", "Feidu-report (2).txt/list", "Feidu-report (3).txt", "foo/a", "FOO (2)/a", "FOO (2)/b"}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("got %q", got)
	}
}
func TestDeviceComponents(t *testing.T) {
	for src, dst := range map[string]string{"con.txt": "_con.txt", "AUX": "_AUX", "LPT2.png": "_LPT2.png", "COM¹": "_COM¹", "config.txt": "config.txt", "COM18": "COM18"} {
		if clean(src) != dst {
			t.Fatalf("got %q for %q", clean(src), src)
		}
	}
}
