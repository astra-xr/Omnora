package main

import (
	"fmt"
	"github.com/andybalholm/cascadia"
	"golang.org/x/net/html"
	"net/url"
	"strings"
)

type field struct{ Name, Selector, Kind string }
type column struct {
	name, kind  string
	selectChild cascadia.Selector
}

func compileColumns(row string, fields []field) ([]column, error) {
	if len(fields) == 0 {
		return nil, nil
	}
	if strings.TrimSpace(row) == "" {
		return nil, fmt.Errorf("请先填写每行的 CSS 选择器")
	}
	if len(fields) > 16 {
		return nil, fmt.Errorf("每组最多 16 列")
	}
	seen := map[string]bool{}
	out := make([]column, 0, len(fields))
	for i, f := range fields {
		name := strings.TrimSpace(f.Name)
		q := strings.TrimSpace(f.Selector)
		if name == "" || len([]rune(name)) > 40 {
			return nil, fmt.Errorf("第 %d 列名称需为 1 到 40 个字符", i+1)
		}
		if seen[name] {
			return nil, fmt.Errorf("列名重复：%s", name)
		}
		seen[name] = true
		switch f.Kind {
		case "text", "href", "src", "title", "alt", "datetime", "content":
		default:
			return nil, fmt.Errorf("无法识别 %s 的提取类型", name)
		}
		c := column{name: name, kind: f.Kind}
		if q != "" {
			if len(q) > 240 {
				return nil, fmt.Errorf("%s 的选择器过长", name)
			}
			selector, e := cascadia.Compile(q)
			if e != nil {
				return nil, fmt.Errorf("%s 的 CSS 选择器有误", name)
			}
			c.selectChild = selector
		}
		out = append(out, c)
	}
	return out, nil
}
func (c column) value(node *html.Node, base *url.URL) string {
	if c.selectChild != nil {
		node = cascadia.Query(node, c.selectChild)
	}
	if node == nil {
		return ""
	}
	switch c.kind {
	case "text":
		return textOf(node)
	case "src":
		for _, k := range []string{"data-original", "data-src", "data-lazy-src", "src"} {
			if u := resolve(base, attr(node, k)); u != "" {
				return u
			}
		}
		return ""
	case "href":
		return resolve(base, attr(node, "href"))
	default:
		return attr(node, c.kind)
	}
}
