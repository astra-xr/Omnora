package main

import (
	"biliglow/douyin"
	"context"
	"errors"
	"fmt"
	"net/url"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"time"
)

type stream struct {
	ID                       int
	Frame                    string `json:"frameRate"`
	FallbackFrame            string `json:"frame_rate"`
	UA                       string
	Base                     string `json:"baseUrl"`
	Alt                      string `json:"base_url"`
	URL                      string
	Backup                   []string `json:"backupUrl"`
	Back                     []string `json:"backup_url"`
	Height, Width, Bandwidth int
	Codecs                   string
}
type playback struct {
	Dash   struct{ Video, Audio []stream }
	Durl   []stream
	Format string
}

func pick(a []stream, compat bool) stream {
	sort.SliceStable(a, func(i, j int) bool {
		x, y := a[i], a[j]
		if compat && strings.HasPrefix(x.Codecs, "avc") != strings.HasPrefix(y.Codecs, "avc") {
			return strings.HasPrefix(x.Codecs, "avc")
		}
		if x.Height != y.Height {
			return x.Height > y.Height
		}
		return x.Bandwidth > y.Bandwidth
	})
	return a[0]
}
func mediaURL(raw string) string {
	u, e := url.Parse(raw)
	if e != nil || u.User != nil || u.Port() != "" || (u.Scheme != "https" && u.Scheme != "http") {
		return ""
	}
	h := strings.ToLower(u.Hostname())
	for _, s := range []string{".bilivideo.com", ".bilivideo.cn", ".bilibili.com", ".akamaized.net"} {
		if strings.HasSuffix(h, s) {
			u.Scheme = "https"
			return u.String()
		}
	}
	return ""
}
func (q *queue) transfer(ctx context.Context, s stream, path string, cb func(int64, int64, float64)) error {
	seen := map[string]bool{}
	last := errors.New("未找到支持的 B 站媒体地址")
	variant := fmt.Sprintf("%d/%dx%d/%s/%d/%.3f", s.ID, s.Width, s.Height, s.Codecs, s.Bandwidth, fps(s))
	cp, _ := readCheckpoint(path)
	var urls []string
	for _, raw := range append(append([]string{s.Base, s.Alt, s.URL}, s.Backup...), s.Back...) {
		u := mediaURL(raw)
		if s.UA != "" {
			u = raw
		}
		if u == "" || seen[u] {
			continue
		}
		seen[u] = true
		if cp.Written > 0 && (cp.Done || cp.Tag != "") && cp.Key == trackKey(u, variant) {
			urls = append([]string{u}, urls...)
		} else {
			urls = append(urls, u)
		}
	}
	for _, u := range urls[:min(4, len(urls))] {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		last = q.fetchTrack(ctx, u, path, s.UA, variant, cb)
		if last == nil {
			return nil
		}

	}
	return last
}
func fps(s stream) float64 {
	f := s.Frame
	if f == "" {
		f = s.FallbackFrame
	}
	a, b, _ := strings.Cut(f, "/")
	x, _ := strconv.ParseFloat(a, 64)
	y, _ := strconv.ParseFloat(b, 64)
	if y > 0 {
		x /= y
	}
	return x
}
func dynamic(s stream) string {
	switch s.ID {
	case 125:
		return "HDR"
	case 126:
		return "DV"
	}
	return "SDR"
}
func label(s stream) string {
	info := fmt.Sprintf("%d×%d %s", s.Width, s.Height, strings.Split(s.Codecs, ".")[0])
	if fps(s) > 0 {
		info += fmt.Sprintf(" %.0f帧", fps(s))
	}
	return info + " " + dynamic(s)
}
func selectStreams(x playback, r recipe, compat bool) (tracks []stream, quality string, e error) {
	if len(x.Dash.Video) > 0 && len(x.Dash.Audio) > 0 {
		candidates := append([]stream{}, x.Dash.Video...)
		score := func(s stream) int {
			v := 0
			if r.Height != 0 && min(s.Height, s.Width) != r.Height {
				v += 100000 + abs(min(s.Height, s.Width)-r.Height)
				if min(s.Height, s.Width) > r.Height {
					v += 10000
				}
			}
			if r.FPS > 0 && int(fps(s)+0.5) != r.FPS {
				v += 20000
			}
			if r.Codec != "" && !strings.HasPrefix(strings.ToLower(s.Codecs), r.Codec) {
				v += 30000
			}
			if r.Range != "" && !strings.EqualFold(r.Range, dynamic(s)) {
				v += 60000
			}
			return v
		}
		pick(candidates, compat && r.Codec == "")
		sort.SliceStable(candidates, func(i, j int) bool { return score(candidates[i]) < score(candidates[j]) })
		v := candidates[0]
		if score(v) > 0 && r.Strict && r.Video != "" {
			return nil, "", errors.New("没有完全匹配的画质、编码或帧率，请调整设置")
		}
		a := pick(x.Dash.Audio, false)
		quality = label(v)
		if score(v) > 0 {
			quality += " · 已替代"
		}
		if r.Video == "" {
			return []stream{a}, fmt.Sprintf("音频 %d kbps", a.Bandwidth/1000), nil
		}
		return []stream{v, a}, quality, nil
	}
	if len(x.Durl) == 1 && strings.Contains(x.Format, "mp4") {
		v := x.Durl[0]
		if r.Strict && ((r.Height != 0 && r.Height != min(v.Width, v.Height)) || r.Codec != "" && !strings.HasPrefix(strings.ToLower(v.Codecs), r.Codec) || r.FPS > 0 || r.Range != "") {
			return nil, "", errors.New("单文件来源无法匹配严格画质设置")
		}
		return x.Durl, "MP4 " + label(v), nil
	}
	return nil, "", errors.New("未获取可用音视频，请检查播放权限")
}
func abs(x int) int {
	if x < 0 {
		return -x
	}
	return x
}
func playbackFor(ctx context.Context, v video, p int) (playback, error) {
	var x playback
	sub, c := context.WithTimeout(ctx, 40*time.Second)
	defer c()
	e := web.play(sub, fmt.Sprintf("/x/player/playurl?bvid=%s&cid=%d&qn=127&fnval=4048&fourk=1", v.Bvid, v.Pages[p-1].Cid), &x)
	return x, e
}
func estimate(a []stream, seconds int) int64 {
	var n int64
	for _, s := range a {
		n += int64(s.Bandwidth) * int64(seconds) / 8
	}
	return n
}
func dyInfo(ctx context.Context, link string, note func(string)) (video, playback, error) {
	pref, _ := web.preferred.Load().(string)
	id, c, ua, e := douyin.Resolve(ctx, link, resolveBrowser(pref, browserPaths()).path, note)
	var x playback
	var v video
	if e != nil {
		return v, x, e
	}
	v.Platform = "抖音"
	v.Bvid = "https://www.douyin.com/video/" + id
	v.Title = c.Title
	v.Desc = c.Title
	v.Owner.Name = c.Author
	v.Pages = []part{{Part: c.Title}}
	x.Format = "mp4"
	for _, s := range c.Sources {
		codec := strings.NewReplacer("H.264", "avc", "H.265", "hev").Replace(s.Codec)
		x.Durl = append(x.Durl, stream{URL: s.URL, Width: s.Width, Height: s.Height, Bandwidth: s.Rate, Codecs: codec, UA: ua})
	}
	return v, x, nil
}
func inspectMixed(ctx context.Context, s string) preview {
	if a := douyin.Inputs(s); len(a) == 1 {
		v, _, e := dyInfo(ctx, a[0].URL, func(string) {})
		if e != nil {
			return preview{Error: e.Error()}
		}
		return preview{Video: v, P: 1}
	}
	return inspect(ctx, s)
}
func (q *queue) run(ctx context.Context, j *job) (path string, err error) {
	defer func() {
		if recover() != nil {
			path = ""
			err = errors.New("媒体格式异常，已停止该任务")
		}
	}()
	var v video
	var x playback
	var e error
	p := 1
	if j.Repair && len(j.Hashes) > 0 {
		q.update(j.Key, func(t *job) { t.Note = "正在校验已有文件" })
	}
	r, old, e := repairInputs(ctx, j)
	if e != nil {
		return "", e
	}
	note := func(s string) { q.update(j.Key, func(t *job) { t.Note = s }) }
	source := j.Link
	if j.Repair && validInput(j.ID) {
		source = j.ID
	}
	if dy(source) {
		v, x, e = dyInfo(ctx, source, note)
	} else {
		v, p, e = lookup(ctx, source)
		v.Platform = "B站"
	}
	if e != nil {
		return "", e
	}
	id := fmt.Sprintf("%s?p=%d", v.Bvid, p)
	if dy(j.Link) {
		id = v.Bvid
	}
	if j.Repair && j.ID != "" && id != j.ID {
		return "", errors.New("作品或分 P 已变化，已停止补齐，请重新核对链接")
	}
	if e = q.setID(j, id); e != nil {
		return "", e
	}
	part := v.Pages[p-1]
	title := v.Title
	if len(v.Pages) > 1 {
		title += fmt.Sprintf(" · P%d %s", p, part.Part)
	}
	q.update(j.Key, func(t *job) { t.Title = title; t.Author = v.Owner.Name; t.Note = "正在获取作品信息" })
	if e = os.MkdirAll(j.Dir, 0755); e != nil {
		return "", errors.New("无法创建保存目录")
	}
	dir := j.cache()
	if !validToken(j.Token) {
		return "", errors.New("无效任务编号")
	}
	if e = os.MkdirAll(dir, 0700); e != nil {
		return "", e
	}
	result := old.video
	if !old.needMedia(r) && old.video == "" {
		q.update(j.Key, func(t *job) { t.State = "downloading"; t.Quality = "附属文件" })
	}
	if old.needMedia(r) {
		if !dy(j.Link) {
			x, e = playbackFor(ctx, v, p)
			if e != nil {
				return "", e
			}
		} else if len(x.Durl) > 0 {
			a := pick(x.Durl, j.Compat)
			for _, s := range x.Durl {
				if (r.Height == 0 || min(s.Width, s.Height) == r.Height) && (r.Codec == "" || strings.HasPrefix(s.Codecs, r.Codec)) {
					if r.Height != 0 || r.Codec != "" {
						a = s
					}
					break
				}
			}
			x.Durl = []stream{a}
		}
		tracks, quality, e := selectStreams(x, r, j.Compat)
		if e != nil {
			return "", e
		}
		est := estimate(tracks, part.Duration)
		if free := freeSpace(dir); free > 0 && free < uint64(est)*2+8<<20 {
			return "", fmt.Errorf("空间不足，预计需要约 %d MB 临时空间", est*2>>20)
		}
		files := []string{filepath.Join(dir, "video.mp4"), filepath.Join(dir, "audio.mp4")}
		if r.Video == "" && len(x.Dash.Audio) > 0 {
			files[0] = filepath.Join(dir, "audio.mp4")
		}
		for i, s := range tracks {
			what := "视频"
			if i == 1 || r.Video == "" {
				what = "音频"
			}
			q.update(j.Key, func(t *job) {
				t.State = "downloading"
				t.Note = what
				t.Quality = quality
				t.Estimate = est
				t.Speed = 0
				t.Size = 0
				t.Received = 0
			})
			if e = q.transfer(ctx, s, files[i], func(n, total int64, speed float64) {
				q.update(j.Key, func(t *job) { t.Received = n; t.Size = total; t.Speed = speed })
			}); e != nil {
				return "", fmt.Errorf("%s：%w", what, e)
			}
		}
		result = files[0]
		if len(tracks) == 2 {
			result = filepath.Join(dir, "merged.mp4")
			q.update(j.Key, func(t *job) { t.Note = "正在合并音视频"; t.Received = 0; t.Size = 0; t.Speed = 0 })
			if e = mux(ctx, files[0], files[1], result); e != nil {
				return "", fmt.Errorf("合并失败：%w", e)
			}
		}
		if r.Video != "" {
			f, e := os.Open(result)
			if e != nil {
				return "", e
			}
			st, e := f.Stat()
			if e == nil {
				e = verifyMP4(f, st.Size())
			}
			f.Close()
			if e != nil {
				os.Remove(files[0] + ".json")
				return "", e
			}
		}
	}
	q.update(j.Key, func(t *job) { t.Note = "正在整理输出"; t.Received = 0; t.Size = 0; t.Speed = 0 })
	path, err = q.writeOutputs(ctx, j, v, p, title, result, dir, r, old)
	if err == nil {
		j.clean()
	}
	return
}
