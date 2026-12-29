package douyin

import (
	"os"
	"os/exec"
)

func attachPipes(cmd *exec.Cmd, in, out *os.File) error {
	cmd.ExtraFiles = []*os.File{in, out}
	return nil
}
func browserExe() string {
	for _, n := range []string{"google-chrome", "chromium", "microsoft-edge"} {
		if p, e := exec.LookPath(n); e == nil {
			return p
		}
	}
	return ""
}
func browserPaths() []string { return []string{browserExe()} }

func reparse(st os.FileInfo) bool { return false }
