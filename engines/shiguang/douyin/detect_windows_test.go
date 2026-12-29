package douyin

import (
	"os"
	"path/filepath"
	"testing"
)

func TestWindowsBrowserDetection(t *testing.T) {
	dir := t.TempDir()
	for _, key := range []string{"ProgramFiles(x86)", "ProgramW6432", "ProgramFiles", "LOCALAPPDATA"} {
		t.Setenv(key, dir)
	}
	if browserExe() != "" {
		t.Fatal("unexpected browser")
	}
	for _, name := range []string{`Microsoft\Edge\Application\msedge.exe`, `Google\Chrome\Application\chrome.exe`, `Chromium\Application\chrome.exe`} {
		path := filepath.Join(dir, name)
		if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, nil, 0600); err != nil {
			t.Fatal(err)
		}
	}
	state, err := handle(&finder{}, command{Op: "detect"})
	if err != nil || state["browsers"] != "Edge · Chrome · Chromium" || len(browserPaths()) != 3 || filepath.Base(browserExe()) != "msedge.exe" {
		t.Fatal(state, err)
	}
}
