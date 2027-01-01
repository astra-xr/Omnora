package main

import (
	"bytes"
	"context"
	"fmt"
	"golang.org/x/net/html/charset"
	"io"
	"net"
	"net/http"
	"net/netip"
	"net/url"
	"strings"
	"time"
	"unicode/utf8"
)

func address(s string) (*url.URL, error) {
	u, e := url.Parse(strings.TrimSpace(s))
	if e != nil || u == nil || u.Hostname() == "" || u.User != nil || (u.Scheme != "https" && u.Scheme != "http") || u.Port() != "" && u.Port() != "80" && u.Port() != "443" {
		return nil, fmt.Errorf("请使用公开 HTTP 或 HTTPS 网址，仅支持 80 和 443 端口")
	}
	if ip, err := netip.ParseAddr(u.Hostname()); err == nil && !public(ip) {
		return nil, fmt.Errorf("不允许访问内网或保留地址")
	}
	u.Fragment = ""
	return u, nil
}

var reserved = []string{"0.0.0.0/8", "100.64.0.0/10", "169.254.0.0/16", "192.0.0.0/24", "192.0.2.0/24", "198.18.0.0/15", "198.51.100.0/24", "203.0.113.0/24", "240.0.0.0/4", "192.88.99.0/24", "2001:2::/48", "2001:10::/28", "2001:20::/28", "3fff::/20", "2001::/32", "2001:db8::/32", "2002::/16"}

func public(ip netip.Addr) bool {
	if ip.Zone() != "" {
		return false
	}
	ip = ip.Unmap()
	if !ip.IsGlobalUnicast() || ip.IsPrivate() || ip.Is6() && !netip.MustParsePrefix("2000::/3").Contains(ip) {
		return false
	}
	for _, s := range reserved {
		if netip.MustParsePrefix(s).Contains(ip) {
			return false
		}
	}
	return true
}
func dial(ctx context.Context, network, addr string) (net.Conn, error) {
	host, port, e := net.SplitHostPort(addr)
	if e != nil {
		return nil, e
	}
	ips, e := net.DefaultResolver.LookupNetIP(ctx, "ip", host)
	if e != nil {
		return nil, fmt.Errorf("无法解析域名 %s", host)
	}
	d := net.Dialer{Timeout: 6 * time.Second}
	for _, ip := range ips {
		if !public(ip) {
			continue
		}
		c, err := d.DialContext(ctx, "tcp", net.JoinHostPort(ip.String(), port))
		if err == nil {
			return c, nil
		}
		e = err
	}
	if e != nil {
		return nil, fmt.Errorf("连接站点失败，请检查网络或导入本地 HTML")
	}
	return nil, fmt.Errorf("不允许访问内网或保留地址")
}

var client = &http.Client{Timeout: 22 * time.Second, Transport: &http.Transport{DialContext: dial, TLSHandshakeTimeout: 8 * time.Second, IdleConnTimeout: 25 * time.Second, MaxConnsPerHost: 3, MaxResponseHeaderBytes: 65536}, CheckRedirect: func(r *http.Request, via []*http.Request) error {
	if len(via) > 5 {
		return fmt.Errorf("重定向次数过多")
	}
	r.Header.Del("Referer")
	_, e := address(r.URL.String())
	return e
}}

func fetch(ctx context.Context, raw string, limit int64) ([]byte, string, string, error) {
	u, e := address(raw)
	if e != nil {
		return nil, "", "", e
	}
	req, e := http.NewRequestWithContext(ctx, "GET", u.String(), nil)
	if e != nil {
		return nil, "", "", e
	}
	req.Header.Set("User-Agent", "Zhaixing/0.9 (Personal offline reader)")
	req.Header.Set("Accept-Language", "zh-CN,zh;q=0.9,en;q=0.7")
	r, e := client.Do(req)
	if e != nil {
		if ctx.Err() != nil {
			return nil, "", "", ctx.Err()
		}
		return nil, "", "", fmt.Errorf("请求失败，请检查网址、重定向或网络连接")
	}
	defer r.Body.Close()
	if r.StatusCode < 200 || r.StatusCode >= 300 {
		return nil, "", "", fmt.Errorf("站点返回 %d，请导入本地 HTML 或检查访问权限", r.StatusCode)
	}
	b, e := io.ReadAll(io.LimitReader(r.Body, limit+1))
	if e != nil {
		return nil, "", "", e
	}
	if int64(len(b)) > limit {
		return nil, "", "", fmt.Errorf("资源超过 %d MB 上限", limit>>20)
	}
	return b, r.Request.URL.String(), r.Header.Get("Content-Type"), nil
}
func pageBody(ctx context.Context, raw string) (string, string, error) {
	b, final, t, e := fetch(ctx, raw, 6<<20)
	if e != nil {
		return "", "", e
	}
	if t != "" && !strings.Contains(t, "html") && !strings.Contains(t, "xml") && !strings.HasPrefix(t, "text/") {
		return "", "", fmt.Errorf("该网址未返回网页或订阅源")
	}
	if !strings.Contains(strings.ToLower(t), "charset=") && utf8.Valid(b) {
		return string(b), final, nil
	}
	reader, e := charset.NewReader(bytes.NewReader(b), t)
	if e != nil {
		return "", "", e
	}
	s, e := io.ReadAll(io.LimitReader(reader, (12<<20)+1))
	if len(s) > 12<<20 {
		return "", "", fmt.Errorf("转码后正文超过 12 MiB")
	}
	return string(s), final, e
}
