// Omnora's private JSONL worker. No HTTP listener, shell, or browsing profile reuse.
package douyin

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"
	"unicode/utf8"
)

type request struct {
	Protocol             int `json:"protocol_version"`
	Tool, Output, Cancel string
	Commit               string `json:"output_commit_id"`
	Params               struct {
		Link   string
		Compat bool
	}
	Saved []string
}

var taskID = regexp.MustCompile("^[0-9a-f]{32}$")

func localPath(p string) bool {
	if !filepath.IsAbs(p) || strings.HasPrefix(filepath.ToSlash(p), "//") || strings.Contains(strings.TrimPrefix(p, filepath.VolumeName(p)), ":") {
		return false
	}
	for dir := filepath.Clean(p); ; dir = filepath.Dir(dir) {
		if st, e := os.Lstat(dir); e == nil {
			if st.Mode()&os.ModeSymlink != 0 || reparse(st) {
				return false
			}
		} else if !os.IsNotExist(e) {
			return false
		}
		if dir == filepath.Dir(dir) {
			break
		}
	}
	return true
}

func download(ctx context.Context, r request, emit func(dict)) (dict, error) {
	items := extractInputs(r.Params.Link)
	if r.Protocol != 1 || r.Tool != "network.douyin" || len(items) != 1 || items[0].URL != r.Params.Link || !taskID.MatchString(r.Commit) || !localPath(r.Output) || !localPath(r.Cancel) {
		return nil, errors.New("下载请求无效，请重新选择本机目录与作品")
	}
	if _, err := os.Stat(r.Cancel); err == nil {
		return nil, context.Canceled
	}
	ctx, cancel := context.WithCancel(ctx)
	defer cancel()
	go func() {
		tick := time.NewTicker(100 * time.Millisecond)
		defer tick.Stop()
		for {
			select {
			case <-ctx.Done():
				return
			case <-tick.C:
				if _, err := os.Stat(r.Cancel); err == nil {
					cancel()
					return
				}
			}
		}
	}()
	if os.MkdirAll(r.Output, 0755) != nil || !localPath(r.Output) {
		return nil, errors.New("不能创建保存目录，请检查权限")
	}
	final := filepath.Join(r.Output, "Omnora-"+r.Commit)
	if _, err := os.Lstat(final); !os.IsNotExist(err) {
		return nil, errors.New("任务输出已存在，请核对历史记录")
	}
	dir, err := os.MkdirTemp(r.Output, ".omnora-media-")
	if err != nil {
		return nil, errors.New("无法创建临时目录，请检查磁盘空间或权限")
	}
	defer os.RemoveAll(dir)
	tr := transfer{seen: map[string]bool{}, progress: func(n, total int64, note string) {
		emit(dict{"event": "progress", "current": n, "total": total, "message": note})
	}}
	for _, v := range r.Saved {
		tr.seen[v] = true
	}
	path, err := tr.run(ctx, items[0], dir, r.Params.Compat)
	if ctx.Err() != nil {
		return nil, ctx.Err()
	}
	if err != nil {
		return nil, err
	}
	info, err := os.Lstat(path)
	if err != nil || !info.Mode().IsRegular() || info.Size() == 0 || !localPath(path) {
		return nil, errNoMP4
	}
	name := filepath.Base(path)
	receipt, _ := json.Marshal(dict{"version": 1, "task_id": r.Commit, "outputs": []dict{{"path": name, "folder": false, "bytes": info.Size()}}})
	if os.WriteFile(filepath.Join(dir, ".omnora-commit.json"), receipt, 0600) != nil {
		return nil, errors.New("无法写入任务回执")
	}
	if ctx.Err() != nil {
		return nil, ctx.Err()
	}
	if _, err = os.Lstat(final); !os.IsNotExist(err) || !localPath(dir) || os.Rename(dir, final) != nil {
		return nil, errors.New("保存冲突或权限不足，未覆盖已有文件")
	}
	return dict{"event": "result", "directory": final, "files": []string{filepath.Join(final, name)}, "mediaID": tr.id, "quality": tr.quality}, nil
}

func runDownload(in io.Reader, out io.Writer) int {
	encoder := json.NewEncoder(out)
	emit := func(d dict) { d["protocol_version"] = 1; encoder.Encode(d) }
	var r request
	raw, e := io.ReadAll(io.LimitReader(in, 1<<20))
	if e != nil || len(raw) >= 1<<20 || json.Unmarshal(raw, &r) != nil {
		emit(dict{"event": "error", "error_code": "invalid_request", "message": "无法读取下载任务"})
		return 1
	}
	result, err := download(context.Background(), r, emit)
	if errors.Is(err, context.Canceled) {
		emit(dict{"event": "cancelled", "error_code": "cancelled", "message": "已取消下载"})
		return 2
	}
	if err != nil {
		emit(dict{"event": "error", "error_code": "media_download", "message": err.Error()})
		return 1
	}
	emit(result)
	return 0
}

func linksFor(text string) ([]input, error) {
	if !utf8.ValidString(text) || utf8.RuneCountInString(text) > 50000 {
		return nil, errors.New("请使用不超过 5 万字符的 UTF-8 文本")
	}
	links := extractInputs(text)
	if len(links) == 0 {
		return nil, errors.New("未识别到作品，请粘贴抖音分享文案、短链接或完整链接")
	}
	if len(links) > 100 {
		return nil, errors.New("每批最多 100 个不同作品，请分批导入")
	}
	return links, nil
}

type command struct {
	Op, Text, Path string
	Seq            int
	IDs            []string
}

func handle(f *finder, c command) (dict, error) {
	switch c.Op {
	case "detect":
		var names []string
		seen := map[string]bool{}
		for _, p := range browserPaths() {
			if p == "" {
				continue
			}
			name := "Chrome"
			lower := strings.ToLower(p)
			if strings.Contains(lower, "brave") {
				name = "Brave"
			} else if strings.Contains(lower, "edge") {
				name = "Edge"
			} else if strings.Contains(lower, "chromium") {
				name = "Chromium"
			}
			if !seen[name] {
				names = append(names, name)
				seen[name] = true
			}
		}
		return dict{"browsers": strings.Join(names, " · ")}, nil
	case "parse", "import":
		text := c.Text
		if c.Op == "import" {
			if !localPath(c.Path) || !strings.EqualFold(filepath.Ext(c.Path), ".txt") {
				return nil, errors.New("请选择本机的普通 TXT 文件")
			}
			st, err := os.Stat(c.Path)
			if err != nil || !st.Mode().IsRegular() || st.Size() > 200003 {
				return nil, errors.New("无法打开文件或文件过大，最多 5 万字符")
			}
			file, err := os.Open(c.Path)
			if err != nil {
				return nil, errors.New("无法读取 TXT，请检查权限")
			}
			defer file.Close()
			b, err := io.ReadAll(io.LimitReader(file, 200004))
			if err != nil || len(b) > 200003 {
				return nil, errors.New("读取 TXT 失败或超出上限")
			}
			text = strings.TrimPrefix(string(b), "\ufeff")
		}
		links, err := linksFor(text)
		if err != nil {
			return nil, err
		}
		return dict{"links": links}, nil
	case "selected":
		items, err := f.selected(c.Seq, c.IDs)
		if err != nil {
			return nil, err
		}
		links := make([]input, 0, len(items))
		for _, h := range items {
			links = append(links, input{desktop(h.ID), h.ID})
		}
		return dict{"links": links}, nil
	case "search":
		return nil, f.start(browserExe(), c.Text)
	case "more":
		return nil, f.load()
	case "stop":
		f.stop()
		return nil, nil
	}
	return nil, errors.New("不支持的网络媒体操作")
}

func session() {
	var f finder
	defer func() { f.stop(); f.wg.Wait() }()
	out := json.NewEncoder(os.Stdout)
	cmds := make(chan command)
	go func() {
		defer close(cmds)
		scan := bufio.NewScanner(os.Stdin)
		scan.Buffer(nil, 512<<10)
		for scan.Scan() {
			var c command
			if json.Unmarshal(scan.Bytes(), &c) == nil {
				cmds <- c
			}
		}
	}()
	tick := time.NewTicker(350 * time.Millisecond)
	defer tick.Stop()
	last := ""
	thumbs := make(chan dict, 4)
	covers := newCovers(thumbs)
	defer covers.stop()
	for {
		select {
		case c, ok := <-cmds:
			if !ok {
				return
			}
			data, e := handle(&f, c)
			if data == nil {
				data = dict{}
			}
			if e != nil {
				data["error"] = e.Error()
			}
			data["op"] = c.Op
			out.Encode(data)
		case d := <-thumbs:
			if d["seq"] == f.snapshot().Seq {
				out.Encode(d)
			}
		case <-tick.C:
		}
		r := f.snapshot()
		if r.Seq == 0 {
			continue
		}
		// Keep Stop available until the final page has finished loading.
		if covers.sync(r) {
			r.Live = true
		}
		r.Keyword = ""
		for i := range r.Items {
			r.Items[i].Cover = ""
		}
		b, _ := json.Marshal(r)
		if string(b) != last {
			last = string(b)
			out.Encode(dict{"search": r})
		}
	}
}

var preferredBrowser string

func RunIPC(browser string) {
	preferredBrowser = browser
	if len(os.Args) == 2 {
		switch os.Args[1] {
		case "--session":
			session()
			return
		case "--download":
			os.Exit(runDownload(os.Stdin, os.Stdout))
		case "--version":
			fmt.Println("Shiguang 2.0.8 / Omnora IPC 1")
			return
		}
	}
	os.Exit(64)
}
