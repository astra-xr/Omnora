package douyin

import (
	"bytes"
	"context"
	"encoding/base64"
	"image"
	_ "image/gif"
	"image/jpeg"
	_ "image/png"
	"io"
	"net/http"
	"sync/atomic"
	"time"

	_ "golang.org/x/image/webp"
)

// Only normalized pixels cross IPC. Never give QML a remote URL or raw web content.
func thumbnail(ctx context.Context, raw string) string {
	if raw == "" || coverURL(raw) != raw {
		return ""
	}
	client := http.Client{Transport: transport, Timeout: 10 * time.Second, CheckRedirect: func(r *http.Request, via []*http.Request) error {
		if len(via) > 3 || coverURL(r.URL.String()) == "" {
			return http.ErrUseLastResponse
		}
		return nil
	}}
	req, e := http.NewRequestWithContext(ctx, "GET", raw, nil)
	if e != nil {
		return ""
	}
	req.Header.Set("Accept", "image/jpeg,image/png,image/webp")
	req.Header.Set("Referer", "https://www.douyin.com/")
	res, e := client.Do(req)
	if e != nil {
		return ""
	}
	defer res.Body.Close()
	if res.StatusCode != 200 || res.ContentLength > 3<<20 {
		return ""
	}
	b, e := io.ReadAll(io.LimitReader(res.Body, (3<<20)+1))
	if e != nil || len(b) > 3<<20 {
		return ""
	}
	c, _, e := image.DecodeConfig(bytes.NewReader(b))
	if e != nil || c.Width <= 0 || c.Height <= 0 || c.Width > 4096 || c.Height > 4096 || c.Height*c.Width > 6000000 {
		return ""
	}
	im, _, e := image.Decode(bytes.NewReader(b))
	if e != nil {
		return ""
	}
	w := min(180, c.Width)
	h := max(1, c.Height*w/c.Width)
	if h > 240 {
		h = 240
		w = max(1, c.Width*h/c.Height)
	}
	dst := image.NewRGBA(image.Rect(0, 0, w, h))
	for y := 0; y < h; y++ {
		for x := 0; x < w; x++ {
			dst.Set(x, y, im.At(x*c.Width/w, y*c.Height/h))
		}
	}
	var buf bytes.Buffer
	if jpeg.Encode(&buf, dst, &jpeg.Options{Quality: 83}) != nil {
		return ""
	}
	return "data:image/jpeg;base64," + base64.StdEncoding.EncodeToString(buf.Bytes())
}

type coverPool struct {
	seq    int
	ctx    context.Context
	stop   context.CancelFunc
	seen   map[string]bool
	out    chan dict
	limit  chan struct{}
	active *atomic.Int32
}

func newCovers(out chan dict) *coverPool {
	return &coverPool{out: out, stop: func() {}, limit: make(chan struct{}, 4)}
}
func (p *coverPool) sync(r results) bool {
	if !r.Live && !r.atLimit {
		p.stop()
		return false
	}
	if r.Seq != p.seq {
		p.stop()
		p.ctx, p.stop = context.WithCancel(context.Background())
		p.seq = r.Seq
		p.seen = map[string]bool{}
		p.active = new(atomic.Int32)
	}
	// Retiring workers from an earlier search must not change the new count.
	ctx, active := p.ctx, p.active
	for _, item := range r.Items {
		if item.Cover == "" || p.seen[item.ID] {
			continue
		}
		p.seen[item.ID] = true
		active.Add(1)
		go func() {
			defer active.Add(-1)
			select {
			case <-ctx.Done():
				return
			case p.limit <- struct{}{}:
			}
			defer func() { <-p.limit }()
			if data := thumbnail(ctx, item.Cover); data != "" {
				select {
				case <-ctx.Done():
				case p.out <- dict{"seq": r.Seq, "id": item.ID, "thumbnail": data}:
				}
			}
		}()
	}
	return active.Load() > 0
}
