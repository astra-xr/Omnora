package main

import (
	"errors"
	"fmt"
	"os"
	"os/exec"
	"syscall"
)

func attachPipes(cmd *exec.Cmd, in, out *os.File) error {
	cmd.ExtraFiles = []*os.File{in, out}
	return nil
}
func browserPaths() []string {
	var paths []string
	for _, n := range []string{"microsoft-edge", "google-chrome", "chromium", "brave-browser"} {
		if p, e := exec.LookPath(n); e == nil {
			paths = append(paths, p)
		}
	}
	return paths
}
func alert(s string) { fmt.Fprintln(os.Stderr, s) }
func pickFolder(label string) (string, error) {
	b, e := exec.Command("zenity", "--file-selection", "--directory", "--title="+label).Output()
	if e != nil {
		return "", errors.New("未选择文件夹")
	}
	return string(b[:len(b)-1]), nil
}
func explore(s string) error { return exec.Command("xdg-open", s).Start() }
func freeSpace(path string) uint64 {
	var s syscall.Statfs_t
	if syscall.Statfs(path, &s) != nil {
		return 0
	}
	return uint64(s.Bsize) * s.Bavail
}
func hide(c *exec.Cmd)          {}
func instance() (func(), error) { return func() {}, nil }

func signalReady() {}
