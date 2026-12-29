package main

import (
	"context"
	"fmt"
	"strings"
	"time"
)

func (q *queue) probe(ctx context.Context, text string, compat bool) dict {
	ctx, c := context.WithTimeout(ctx, 60*time.Second)
	defer c()
	q.mu.Lock()
	r := q.cfg.Recipe
	dir := q.dir
	q.mu.Unlock()
	var x playback
	var v video
	var err error
	p := 1
	a := mixed(text)
	if len(a) == 0 {
		return dict{"Error": "请粘贴视频地址"}
	}
	if dy(a[0].URL) {
		v, x, err = dyInfo(ctx, a[0].URL, func(string) {})
	} else {
		v, p, err = lookup(ctx, a[0].URL)
		if err == nil {
			x, err = playbackFor(ctx, v, p)
		}
	}
	if err != nil {
		return dict{"Error": err.Error()}
	}
	opts := []string{}
	for _, s := range append(x.Dash.Video, x.Durl...) {
		opts = append(opts, label(s))
	}
	if len(x.Durl) > 1 {
		x.Durl = []stream{pick(x.Durl, compat)}
	}
	tracks, quality, e := selectStreams(x, r, compat)
	if e != nil {
		quality = e.Error()
	}
	return dict{"Title": v.Title, "Selected": quality, "Available": strings.Join(opts, " / "), "Estimate": estimate(tracks, v.Pages[p-1].Duration), "Free": freeSpace(dir), "Part": fmt.Sprintf("P%d", p)}
}
