package main

import (
	"context"
	"os"
	"path/filepath"
	"testing"
)

// The optional destination lets the installed Qt client consume real exports.
func TestOmnoraMediaExport(t *testing.T) {
	dir := os.Getenv("HANDOFF_TEST_DIR")
	media := os.Getenv("TEST_MEDIA")
	if dir == "" || media == "" || ffmpeg() == "" {
		t.Skip("requires isolated destination, local test video and FFmpeg")
	}
	if err := os.Mkdir(dir, 0700); err != nil {
		t.Fatal(err)
	}
	tmp := filepath.Join(dir, "temp")
	if err := os.Mkdir(tmp, 0700); err != nil {
		t.Fatal(err)
	}
	data, err := os.ReadFile(media)
	if err != nil {
		t.Fatal(err)
	}
	copyPath := filepath.Join(tmp, "test.mp4")
	if err := os.WriteFile(copyPath, data, 0600); err != nil {
		t.Fatal(err)
	}
	q := newQueue(dir, "")
	q.cfg.Recipe = recipe{Video: "mp4", Audio: "mp3", Meta: "json", Desc: "md", Cover: "webp", Workflow: "handoff"}
	if _, err := q.add("av2", false); err != nil {
		t.Fatal(err)
	}
	j := q.jobs[0]
	j.ID = "BV1xx411c7mD?p=1"
	var v video
	v.Pages = []part{{}}
	v.Desc = "本机生成的测试片段"
	_, err = q.outputs(context.Background(), j, v, 1, "中文 课程", copyPath, tmp)
	if err != nil || len(j.Files) != 6 {
		t.Fatal(err, j.Warning, len(j.Files))
	}
}
