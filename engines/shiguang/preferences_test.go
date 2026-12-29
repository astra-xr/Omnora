package main

import (
	"os"
	"path/filepath"
	"testing"
)

func TestEdgeDefault(t *testing.T) {
	paths := []string{"/Google/Chrome/Application/chrome.exe", "/Microsoft/Edge/Application/msedge.exe", "/Chromium/Application/chrome.exe", "/BraveSoftware/Brave-Browser/Application/brave.exe"}
	for _, id := range []string{"edge", "chrome", "chromium", "brave"} {
		if c := resolveBrowser(id, paths); c.ID != id {
			t.Fatal(c)
		}
	}
	if resolveBrowser("", paths).ID != "edge" || resolveBrowser("edge", paths[:1]).ID != "chrome" || resolveBrowser("chrome", nil).Available {
		t.Fatal("fallback")
	}
}
func TestPreferencePersistence(t *testing.T) {
	root := t.TempDir()
	t.Setenv("XDG_CONFIG_HOME", root)
	t.Setenv("AppData", root)
	dir, path, id := settings()
	if id != "edge" || path != filepath.Join(root, "BiliGlow", "settings.json") {
		t.Fatal(path, id)
	}
	s := service{q: newQueue(dir, ""), config: path, preferred: id}
	paths := []string{"/Google/Chrome/Application/chrome.exe"}
	if r := s.browserSettings(true, "chrome", paths); r.Error != "" {
		t.Fatal(r)
	}
	if d, _, pref := settings(); d != dir || pref != "chrome" {
		t.Fatal(d, pref)
	}
	if r := s.browserSettings(true, "edge", paths); r.Error == "" {
		t.Fatal("missing browser accepted")
	}
	if r := s.browserSettings(true, "/unknown.exe", paths); r.Error == "" {
		t.Fatal("arbitrary path accepted")
	}
	s.q.dir = root
	if e := s.persist(s.preferred); e != nil {
		t.Fatal(e)
	}
	if d, _, pref := settings(); d != root || pref != "chrome" {
		t.Fatal(d, pref)
	}
	if e := os.WriteFile(path, []byte(`{"Dir":"/tmp"}`), 0600); e != nil {
		t.Fatal(e)
	}
	if _, _, pref := settings(); pref != "edge" {
		t.Fatal(pref)
	}
}
