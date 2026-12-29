package douyin

import (
	"context"
	"errors"
	"fmt"
	"sort"
	"time"
)

func openBrowser(ctx context.Context, exe string) (*engine, error) {
	b, e := startEngine(ctx, exe)
	if e == nil || ctx.Err() != nil {
		return b, e
	}
	for _, alt := range browserPaths() {
		if alt == exe || alt == "" {
			continue
		}
		b, e = startEngine(ctx, alt)
		if e == nil || ctx.Err() != nil {
			break
		}
	}
	return b, e
}

type transfer struct {
	seen     map[string]bool
	id       string
	quality  string
	progress func(int64, int64, string)
}

func (t *transfer) identify(id string) error {
	if id != "" && t.seen[id] {
		return errors.New("该作品已保存，已跳过重复的分享链接")
	}
	t.id = id
	return nil
}

func (t *transfer) run(ctx context.Context, in input, dir string, compat bool) (string, error) {
	id, link := in.ID, in.URL
	status := func(note string) { t.progress(0, 0, note) }
	status("正在识别作品")
	if id == "" {
		id, _ = fetchPage(ctx, link)
	}
	if e := t.identify(id); e != nil {
		return "", e
	}
	if ctx.Err() != nil {
		return "", ctx.Err()
	}
	if id != "" {
		_, c := fetchPage(ctx, share(id))
		if e := c.restriction(); e != nil {
			return "", e
		}
		if len(c.Sources) > 0 {
			p, e := t.save(ctx, c, id, dir, compat, mediaUA, 2)
			var local localError
			if e == nil || errors.As(e, &local) || ctx.Err() != nil {
				return p, e
			}
		}
	}
	if ctx.Err() != nil {
		return "", ctx.Err()
	}

	status("正在打开抖音作品页")
	exe := browserExe()
	if exe == "" {
		return "", errors.New("动态作品需要 Edge、Chrome 或 Chromium，请安装后重试")
	}
	player, e := openBrowser(ctx, exe)
	if e != nil {
		return "", errors.New("浏览器无法启动，请检查安装和临时目录权限")
	}
	defer player.close()
	status("正在读取作品，请保留抖音窗口")
	id, c, e := player.resolve(ctx, in, status)
	if e != nil {
		return "", e
	}
	if e = t.identify(id); e != nil {
		return "", e
	}
	return t.save(ctx, c, id, dir, compat, player.ua, 6)
}
func (t *transfer) save(ctx context.Context, c clip, id, dir string, compat bool, ua string, limit int) (string, error) {
	if e := c.restriction(); e != nil {
		return "", e
	}
	if !numberID.MatchString(id) {
		return "", errors.New("未能核对作品编号")
	}
	if compat {
		sort.SliceStable(c.Sources, func(i, j int) bool { return c.Sources[i].Codec == "H.264" && c.Sources[j].Codec != "H.264" })
	}
	name := basename(dir, id, c)
	var last error = errors.New("未找到可用的无水印播放地址")
	for i, s := range c.Sources {
		if i >= limit {
			break
		}
		if ctx.Err() != nil {
			return "", ctx.Err()
		}

		t.quality = resolution(s)
		if s.Codec != "" {
			t.quality += " · " + s.Codec
		}
		note := "正在下载 · " + t.quality
		if i > 0 {
			note = fmt.Sprintf("备用来源 %d · %s", i, t.quality)
		}
		t.progress(0, 0, note)
		lastTick := time.Time{}
		path, e := fetchMovie(ctx, s, dir, name, ua, func(n, total int64, speed float64) {
			if time.Since(lastTick) < 180*time.Millisecond && n != total {
				return
			}
			lastTick = time.Now()
			t.progress(n, total, fmt.Sprintf("%s · %.1f MiB · %.1f MiB/s", note, float64(n)/(1<<20), speed/(1<<20)))
		})
		if e == nil {
			return path, nil
		}
		var local localError
		if errors.As(e, &local) {
			return "", e
		}
		last = e
	}
	return "", last
}
