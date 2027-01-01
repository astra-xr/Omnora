package main

import (
	"context"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"runtime"
	"strconv"
	"strings"
	"sync"
	"time"
)

func ffmpeg() string {
	n := "ffmpeg"
	if runtime.GOOS == "windows" {
		n += ".exe"
	}
	if e, err := os.Executable(); err == nil {
		p := filepath.Join(filepath.Dir(e), "engines", "ffmpeg", n)
		if s, err := os.Lstat(p); err == nil && s.Mode().IsRegular() {
			return p
		}
		p = filepath.Join(filepath.Dir(e), n)
		if s, e := os.Stat(p); e == nil && s.Mode().IsRegular() {
			return p
		}
	}
	if p, e := exec.LookPath(n); e == nil && filepath.IsAbs(p) {
		return p
	}
	return ""
}
func convert(ctx context.Context, in, out string, args ...string) error {
	bin := ffmpeg()
	if bin == "" {
		return errors.New("未找到 FFmpeg，请放在程序同目录或加入 PATH")
	}
	argv := []string{"-nostdin", "-loglevel", "error", "-y", "-protocol_whitelist", "file,pipe", "-i", in}
	cmd := exec.CommandContext(ctx, bin, append(append(argv, args...), out)...)
	hide(cmd)
	if e := cmd.Run(); e != nil {
		return errors.New("FFmpeg 处理失败，请检查格式、编码支持和磁盘空间")
	}
	return nil
}

var reserved = regexp.MustCompile(`(?i)^(con|prn|aux|nul|com[1-9]|lpt[1-9])($|\.)`)

func clean(s string) string {
	s = strings.Trim(unsafeChar.ReplaceAllString(s, "_"), ". ")
	if s == "" {
		return "未分类"
	}
	if reserved.MatchString(s) {
		s = "_" + s
	}
	r := []rune(s)
	if len(r) > 62 {
		r = r[:62]
	}
	return strings.TrimRight(string(r), " .")
}
func destination(j *job, v video, p int, title string) (string, string) {
	id := strings.TrimPrefix(v.Bvid, "https://www.douyin.com/video/")
	template := j.Recipe.Template
	if template == "" && j.Recipe.Workflow == "archive" {
		template = "{平台}/{UP主}/{合集名称}/{序号}-{视频标题}-{编号}"
	}
	if template == "" {
		return j.Dir, basename(j.Dir, fmt.Sprintf("%s-P%d", id, p), job{Title: title, Author: v.Owner.Name})
	}
	season := v.Title
	if v.Season != nil && v.Season.Title != "" {
		season = v.Season.Title
	}
	repl := strings.NewReplacer("{平台}", clean(v.Platform), "{UP主}", clean(v.Owner.Name), "{合集名称}", clean(season), "{序号}", fmt.Sprintf("%03d", j.Key), "{视频标题}", clean(title), "{标题}", clean(title), "{分P}", fmt.Sprintf("P%03d", p), "{画质}", clean(j.Quality), "{编号}", clean(id), "{日期}", time.Now().Format("2006-01-02"))
	a := strings.Split(strings.ReplaceAll(template, "\\", "/"), "/")
	out := j.Dir
	for _, x := range a[:len(a)-1] {
		out = filepath.Join(out, clean(repl.Replace(x)))
	}
	return out, clean(repl.Replace(a[len(a)-1]))
}

var publishing sync.Mutex

// Preserve a validated source track even on filesystems without hard links.
// All writes are to a fresh file in the job directory, never the final path.
func stageAudio(ctx context.Context, src *os.File, out string) error {
	info, err := src.Stat()
	if err != nil || !info.Mode().IsRegular() || info.Size() <= 0 {
		return errors.New("原始音轨不可用")
	}
	if err = ctx.Err(); err != nil {
		return err
	}
	if err = os.Link(src.Name(), out); err == nil {
		if target, e := os.Lstat(out); e != nil || !os.SameFile(info, target) {
			return errors.New("原始音轨已替换")
		}
		return nil
	}
	dst, err := os.OpenFile(out, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return err
	}
	reader := io.NewSectionReader(src, 0, info.Size())
	for remaining := info.Size(); remaining > 0; {
		if err = ctx.Err(); err != nil {
			break
		}
		var n int64
		n, err = io.CopyN(dst, reader, min(remaining, 1<<20))
		if err != nil {
			break
		}
		remaining -= n
	}
	if err == nil {
		err = dst.Sync()
	}
	if closeErr := dst.Close(); err == nil {
		err = closeErr
	}
	return err
}

func (q *queue) outputs(ctx context.Context, j *job, v video, p int, title, media, tmp string) (string, error) {
	r, old, err := repairInputs(ctx, j)
	if err != nil {
		return "", err
	}
	return q.writeOutputs(ctx, j, v, p, title, media, tmp, r, old)
}
func (q *queue) writeOutputs(ctx context.Context, j *job, v video, p int, title, media, tmp string, r recipe, old retained) (string, error) {
	dir, stem := destination(j, v, p, title)
	if old.dir != "" {
		dir = old.dir
		stem = old.stem
	}
	if e := os.MkdirAll(dir, 0755); e != nil {
		return "", errors.New("无法创建归档目录，请缩短模板或检查权限")
	}
	var files, issues, ready []string
	files = old.paths
	bytes := old.bytes
	run := func(ext string, fn func(string) error) {
		if ctx.Err() != nil {
			return
		}
		out := filepath.Join(tmp, "ready"+ext)
		os.Remove(out)
		if e := fn(out); e != nil {
			issues = append(issues, ext+" "+e.Error())
			return
		}
		if ctx.Err() != nil {
			return
		}
		ready = append(ready, ext)
	}
	write := func(ext string, b []byte) { run(ext, func(out string) error { return os.WriteFile(out, b, 0600) }) }
	if r.Video != "" {
		run("."+r.Video, func(out string) error {
			if r.Video == "mp4" {
				if e := os.Link(media, out); e == nil {
					return nil
				}
				return os.Rename(media, out)
			}
			return convert(ctx, media, out, "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy")
		})
	}
	if r.Video == "mp4" {
		media = filepath.Join(tmp, "ready.mp4")
	}
	if r.Audio != "" {
		run("."+r.Audio, func(out string) error {
			if r.Audio == "m4a" && r.Bitrate == 0 {
				track := filepath.Join(tmp, "audio.mp4")
				if f, e := os.Open(track); e == nil {
					defer f.Close()
					_, e = parseTrack(ctx, f, 2, "soun")
					if e == nil {
						return stageAudio(ctx, f, out)
					}
				}
			}
			args := []string{"-vn", "-c:a", map[string]string{"flac": "flac", "mp3": "libmp3lame", "m4a": "aac"}[r.Audio]}
			if r.Bitrate > 0 && r.Audio != "flac" {
				args = append(args, "-b:a", strconv.Itoa(r.Bitrate)+"k")
			}
			return convert(ctx, media, out, args...)
		})
	}
	if r.Cover != "" {
		run(".cover."+r.Cover, func(out string) error {
			if v.Pic == "" {
				if media == "" || j.Recipe.Video == "" {
					return errors.New("未提供封面")
				}
				return convert(ctx, media, out, "-frames:v", "1")
			}
			b, e := asset(ctx, v.Pic, "image")
			if e != nil {
				return e
			}
			raw := filepath.Join(tmp, "cover.image")
			if e = os.WriteFile(raw, b, 0600); e != nil {
				return e
			}
			if r.Cover == "jpg" && len(b) > 3 && b[0] == 255 && b[1] == 216 {
				return os.Rename(raw, out)
			}
			return convert(ctx, raw, out, "-frames:v", "1")
		})
	}
	if r.Desc != "" {
		s := title + "\n" + v.Owner.Name + "\n\n" + v.Desc
		if r.Desc == "md" {
			s = "# " + s
		}
		write("."+r.Desc, []byte(s))
	}
	if r.Meta == "json" {
		b, _ := json.MarshalIndent(v, "", "  ")
		write(".json", b)
	}
	if r.Meta == "csv" {
		write(".csv", csvBytes([][]string{{"标题", "作者", "编号", "分P", "时长", "播放", "点赞", "简介"}, {title, v.Owner.Name, v.Bvid, fmt.Sprint(p), fmt.Sprint(v.Pages[p-1].Duration), fmt.Sprint(v.Stat.View), fmt.Sprint(v.Stat.Like), v.Desc}}))
	}
	if r.Sub != "" {
		run(".sub."+r.Sub, func(out string) error { return caption(ctx, v, p, r.Sub, out, false) })
	}
	if r.Dan != "" {
		run(".danmu."+r.Dan, func(out string) error { return caption(ctx, v, p, r.Dan, out, true) })
	}
	if r.Workflow == "compress" && media != "" {
		run(".small.mp4", func(out string) error {
			return convert(ctx, media, out, "-c:v", "libx264", "-crf", "26", "-preset", "fast", "-c:a", "aac", "-movflags", "+faststart")
		})
	}
	if ctx.Err() != nil {
		return "", ctx.Err()
	}
	// Hash prepared outputs before acquiring the cross-job publication lock.
	prepared := map[string]string{}
	var sums []string
	for _, path := range old.paths {
		for i, f := range j.Files {
			if f == path && i < len(j.Hashes) {
				sums = append(sums, j.Hashes[i])
				break
			}
		}
	}
	if len(ready) > 0 {
		q.update(j.Key, func(t *job) { t.Note = "正在计算文件校验值" })
	}
	for _, ext := range ready {
		sum, e := digestFile(ctx, filepath.Join(tmp, "ready"+ext))
		if e != nil {
			return "", fmt.Errorf("计算 %s 校验值失败：%w", ext, e)
		}
		prepared[ext] = sum
	}
	publishing.Lock()
	defer publishing.Unlock()
	if ctx.Err() != nil {
		return "", ctx.Err()
	}
	base := stem
	for i := 2; i <= 1000; i++ {
		clash := false
		for _, ext := range ready {
			if _, e := os.Lstat(filepath.Join(dir, stem+ext)); e == nil {
				clash = true
				break
			}
		}
		if !clash {
			break
		}
		stem = fmt.Sprintf("%s (%d)", base, i)
	}
	commit := func(ext string) {
		out := filepath.Join(tmp, "ready"+ext)
		path, e := publish(out, dir, stem, ext)
		if e != nil {
			issues = append(issues, ext+" 保存失败，请检查路径与可用空间")
			return
		}
		files = append(files, path)
		sums = append(sums, prepared[ext])
		if st, e := os.Stat(path); e == nil {
			bytes += st.Size()
		}
	}
	for _, ext := range ready {
		commit(ext)
	}
	if r.Workflow == "handoff" && len(files) > 0 && len(issues) == 0 {
		b, _ := json.MarshalIndent(dict{"schema": "shiguang.files.v1", "source": j.ID, "files": files, "title": title}, "", "  ")
		if e := os.WriteFile(filepath.Join(tmp, "ready.omnora.json"), b, 0600); e == nil {
			prepared[".omnora.json"] = fmt.Sprintf("%x", sha256.Sum256(b))
			commit(".omnora.json")
		} else {
			issues = append(issues, "万象清单写入失败")
		}
	}
	warning := strings.Join(issues, "；")
	if len(files) == 0 {
		if warning == "" {
			warning = "没有可保存的内容"
		}
		return "", errors.New(warning)
	}
	var sizes []int64
	for _, f := range files {
		st, e := os.Lstat(f)
		if e != nil || !st.Mode().IsRegular() || st.Size() <= 0 {
			sizes = nil
			break
		}
		sizes = append(sizes, st.Size())
	}
	q.update(j.Key, func(t *job) {
		if len(sums) != len(files) {
			sums = nil
		}
		t.Hashes = sums
		t.RepairSizes = sizes
		t.outputSizes = sizes
		t.Files = files
		t.Warning = warning
		t.Received = bytes
		t.Size = bytes
	})
	return files[0], nil
}
