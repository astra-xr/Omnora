package main

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
)

func attachPipes(cmd *exec.Cmd, in, out *os.File) error {
	handles := []syscall.Handle{syscall.Handle(in.Fd()), syscall.Handle(out.Fd())}
	for _, h := range handles {
		if e := syscall.SetHandleInformation(h, syscall.HANDLE_FLAG_INHERIT, syscall.HANDLE_FLAG_INHERIT); e != nil {
			return e
		}
	}
	cmd.SysProcAttr = &syscall.SysProcAttr{AdditionalInheritedHandles: handles}
	cmd.Args = append(cmd.Args, fmt.Sprintf("--remote-debugging-io-pipes=%d,%d", handles[0], handles[1]))
	return nil
}
func browserPaths() []string {
	var paths []string
	seen := map[string]bool{}
	for _, path := range []string{`Microsoft\Edge\Application\msedge.exe`, `Google\Chrome\Application\chrome.exe`, `Chromium\Application\chrome.exe`} {
		for _, env := range []string{"ProgramFiles(x86)", "ProgramW6432", "ProgramFiles", "LOCALAPPDATA"} {
			if dir := os.Getenv(env); filepath.IsAbs(dir) {
				name := filepath.Join(dir, path)
				if s, e := os.Stat(name); e == nil && !s.IsDir() {
					if !seen[name] {
						paths = append(paths, name)
						seen[name] = true
					}
				}
			}
		}
	}
	return paths
}
func browserExe() string {
	paths := browserPaths()
	// Some Windows Edge launchers hand off to a different process, losing
	// the inherited pipes. Prefer a direct Chromium binary when available.
	for _, path := range paths {
		if filepath.Base(path) == "chrome.exe" {
			return path
		}
	}
	if len(paths) > 0 {
		return paths[0]
	}
	return ""
}

func reparse(st os.FileInfo) bool {
	d, ok := st.Sys().(*syscall.Win32FileAttributeData)
	return !ok || d.FileAttributes&syscall.FILE_ATTRIBUTE_REPARSE_POINT != 0
}
