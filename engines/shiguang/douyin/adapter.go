package douyin

import (
	"context"
	"errors"
	"net/http"
)

func Inputs(s string) []input { return extractInputs(s) }

type Clip = clip

func Resolve(ctx context.Context, link, exe string, note func(string)) (string, Clip, string, error) {
	a := extractInputs(link)
	if len(a) != 1 || a[0].URL != link {
		return "", Clip{}, "", errors.New("抖音链接无效")
	}
	id := a[0].ID
	if id == "" {
		id, _ = fetchPage(ctx, link)
	}
	if id != "" {
		_, c := fetchPage(ctx, share(id))
		if e := c.restriction(); e != nil {
			return id, c, "", e
		}
		if len(c.Sources) > 0 {
			return id, c, mediaUA, nil
		}
	}
	if exe == "" {
		return "", Clip{}, "", errors.New("抖音动态作品需要 Edge 或 Chrome")
	}
	note("正在打开抖音作品页，请保留独立窗口")
	b, e := startEngine(ctx, exe)
	if e != nil {
		return "", Clip{}, "", errWindow
	}
	defer b.close()
	id, c, e := b.resolve(ctx, input{link, id}, note)
	if e == nil {
		e = c.restriction()
	}
	if !numberID.MatchString(id) || len(c.Sources) == 0 {
		if e == nil {
			e = errNetwork
		}
	}
	return id, c, b.ua, e
}
func Media(r *http.Request, ua string) (*http.Response, error) {
	if cleanMedia(r.URL.String()) == "" || r.URL.Scheme != "https" {
		return nil, errNetwork
	}
	r.Header.Set("Referer", "https://www.douyin.com/")
	r.Header.Set("User-Agent", ua)
	c := http.Client{Transport: transport, CheckRedirect: func(n *http.Request, via []*http.Request) error {
		if len(via) > 6 || n.URL.Scheme != "https" || cleanMedia(n.URL.String()) == "" {
			return http.ErrUseLastResponse
		}
		n.Header.Set("Referer", "https://www.douyin.com/")
		return nil
	}}
	return c.Do(r)
}
