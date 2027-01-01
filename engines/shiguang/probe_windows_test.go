package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"syscall"
	"testing"
	"time"
)

// Reuse only this test executable. No browser, real profile or network.
func TestProbeJobHelper(t *testing.T) {
	if !probing() || len(os.Args) != 5 || os.Args[2] != "--" {
		return
	}
	role, marker := os.Args[3], os.Args[4]
	switch role {
	case "parent":
		cmd := exec.Command(os.Args[0], "-test.run=^TestProbeJobHelper$", "--", "leaf", marker)
		hide(cmd)
		if err := cmd.Start(); err != nil {
			t.Fatal(err)
		}
		cmd.Process.Release()
	case "leaf":
		if err := os.WriteFile(marker, []byte(strconv.Itoa(os.Getpid())), 0600); err != nil {
			t.Fatal(err)
		}
		time.Sleep(45 * time.Second)
	}
}

func TestProbeJobDrainsDescendants(t *testing.T) {
	t.Setenv("OMNORA_SHIGUANG", "1")
	t.Setenv("OMNORA_UI_PROBE", "1")
	exe, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	marker := filepath.Join(t.TempDir(), "自检 子进程")
	stop, err := startProbeJob(exe, "-test.run=^TestProbeJobHelper$", "--", "parent", marker)
	if err != nil {
		t.Fatal(err)
	}
	defer stop()
	var pid int
	for until := time.Now().Add(15 * time.Second); time.Now().Before(until); {
		data, _ := os.ReadFile(marker)
		if pid, _ = strconv.Atoi(string(data)); pid > 0 {
			break
		}
		time.Sleep(50 * time.Millisecond)
	}
	if pid == 0 {
		t.Fatal("probe descendant did not start")
	}
	h, err := syscall.OpenProcess(syscall.SYNCHRONIZE, false, uint32(pid))
	if err != nil {
		t.Fatal(err)
	}
	defer syscall.CloseHandle(h)
	if result, err := syscall.WaitForSingleObject(h, 0); err != nil || result != syscall.WAIT_TIMEOUT {
		t.Fatal("descendant exited prematurely", result, err)
	}
	if err := stop(); err != nil {
		t.Fatal(err)
	}
	if result, err := syscall.WaitForSingleObject(h, 5000); err != nil || result != syscall.WAIT_OBJECT_0 {
		t.Fatal("descendant still active", result, err)
	}
	if err := stop(); err != nil {
		t.Fatal("repeat cleanup failed", err)
	}
}

func TestProbeJobRequiresIsolation(t *testing.T) {
	root := t.TempDir()
	t.Setenv("OMNORA_SHIGUANG", "1")
	t.Setenv("OMNORA_UI_PROBE", "0")
	if _, err := startProbeJob(os.Args[0]); err == nil {
		t.Fatal("job available outside self-test")
	}
	t.Setenv("OMNORA_UI_PROBE", "1")
	t.Setenv("APPDATA", root)
	t.Setenv("LOCALAPPDATA", t.TempDir())
	t.Setenv("USERPROFILE", root)
	if _, err := startProbeBrowser(os.Args[0], ""); err == nil {
		t.Fatal("accepted inconsistent profile")
	}
	if _, err := startProbeJob(filepath.Join(root, "missing.exe")); err == nil {
		t.Fatal("missing executable accepted")
	}
}
