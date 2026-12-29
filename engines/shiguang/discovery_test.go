package main

import (
	"context"
	"net/url"
	"os"
	"strings"
	"testing"
	"time"
)

func TestSourceURL(t *testing.T) {
	for _, v := range []string{"2", "UID: 2", "https://space.bilibili.com/2/upload/video?from=foo"} {
		s, e := pageAddress("webSpace", v)
		if e != nil || s != "https://space.bilibili.com/2/upload/video" {
			t.Fatal(s, e)
		}
	}
	for _, v := range []string{"https://space.bilibili.com.evil/2", "https://example.org/2", "-1", "0", ""} {
		if _, e := pageAddress("webSpace", v); e == nil {
			t.Fatal(v)
		}
	}
	str := "编程 & Go + 中文"
	s, e := pageAddress("webSearch", str)
	u, _ := url.Parse(s)
	if e != nil || u.Query().Get("keyword") != str {
		t.Fatal(s)
	}
}
func TestPortalState(t *testing.T) {
	p := &portal{}
	for _, op := range []string{"webVerify", "webRead", "webNext"} {
		if p.action(context.Background(), op, "").Error == "" {
			t.Fatal(op)
		}
	}
	if p.action(context.Background(), "webEnd", "").Open {
		t.Fatal("left open")
	}
}
func TestBrowserFixture(t *testing.T) {
	exe := os.Getenv("TEST_BROWSER")
	if exe == "" {
		t.Skip()
	}
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	b, e := startEngine(ctx, exe)
	if e != nil {
		t.Fatal(e)
	}
	p := portal{b: b, source: "https://search.bilibili.com/video?keyword=go"}
	defer p.shutdown()
	dir := b.dir
	tab, e := p.newTab(ctx)
	if e != nil {
		t.Fatal(e)
	}
	var ok bool
	if e = p.eval(ctx, tab, `(()=>{document.body.innerHTML='<div class="bili-video-card"><a href="https://www.bilibili.com/video/BV1xx411c7mD"><h3>Go 入门</h3></a><span class="bili-video-card__info--author">作者</span><a href="https://www.bilibili.com/video/BV1xx411c7mD">重复</a></div><button>下一页</button>';return true})()`, &ok); e != nil {
		t.Fatal(e)
	}
	var got answer
	if e = p.eval(ctx, tab, p.expression(false), &got); e == nil && len(got.Items) > 0 {
		t.Fatal("wrong origin")
	}
	expr := func(n bool) string {
		return strings.Replace(p.expression(n), "const expected=", "const location=new URL('https://search.bilibili.com/video?keyword=go');const expected=", 1)
	}
	if e = p.eval(ctx, tab, expr(false), &got); e != nil || len(got.Items) != 1 || got.Items[0].Title != "Go 入门" || got.Items[0].Author != "作者" {
		t.Fatal(got, e)
	}
	var key string
	if e = p.eval(ctx, tab, expr(true), &key); e != nil || key != "BV1xx411c7mD" {
		t.Fatal(key, e)
	}
	p.shutdown()
	if _, e = os.Stat(dir); !os.IsNotExist(e) {
		t.Fatal("temp data retained")
	}
}
