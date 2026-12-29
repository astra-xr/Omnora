package main

import (
	"encoding/xml"
	"fmt"
	"github.com/andybalholm/cascadia"
	"golang.org/x/net/html"
	"net/url"
	"path"
	"strings"
)

type item struct{ Kind, Name, URL string }
type result struct {
	Headers                    []string
	Title, URL, Text, Markdown string
	Items                      []item
	Rows                       [][]string
}

func attr(n *html.Node, k string) string {
	for _, a := range n.Attr {
		if a.Key == k {
			return strings.TrimSpace(a.Val)
		}
	}
	return ""
}
func walk(n *html.Node, f func(*html.Node) bool) {
	if n == nil {
		return
	}
	if !f(n) {
		return
	}
	for c := n.FirstChild; c != nil; c = c.NextSibling {
		walk(c, f)
	}
}
func textOf(n *html.Node) string {
	var b strings.Builder
	walk(n, func(n *html.Node) bool {
		if n.Type == html.TextNode {
			b.WriteString(n.Data)
			b.WriteString(" ")
		}
		return n.Type != html.ElementNode || !skip(n)
	})
	return strings.Join(strings.Fields(b.String()), " ")
}
func skip(n *html.Node) bool {
	switch n.Data {
	case "script", "style", "noscript", "template", "iframe", "svg", "nav", "footer", "form":
		return true
	}
	return false
}
func resolve(base *url.URL, raw string) string {
	raw = strings.TrimSpace(raw)
	if raw == "" || strings.HasPrefix(raw, "#") || len(raw) > 8192 {
		return ""
	}
	u, e := url.Parse(raw)
	if e != nil {
		return ""
	}
	if base != nil {
		u = base.ResolveReference(u)
	}
	v, e := address(u.String())
	if e != nil {
		return ""
	}
	return v.String()
}
func first(n *html.Node, sel string) *html.Node { return cascadia.Query(n, cascadia.MustCompile(sel)) }
func truncate(s string) string {
	r := []rune(s)
	if len(r) > 160 {
		return string(r[:160])
	}
	return s
}
func parse(raw, source, selector string) (result, error) {
	return parseFields(raw, source, selector, nil)
}
func parseFields(raw, source, selector string, fields []field) (result, error) {
	out := result{URL: source, Items: []item{}, Rows: [][]string{}}
	cols, err := compileColumns(selector, fields)
	if err != nil {
		return out, err
	}
	for _, c := range cols {
		out.Headers = append(out.Headers, c.name)
	}
	if len(raw) > 12<<20 {
		return out, fmt.Errorf("网页太大")
	}
	root, e := html.Parse(strings.NewReader(raw))
	if e != nil {
		return out, e
	}
	base, _ := address(source)
	if node := first(root, "base[href]"); node != nil {
		if u, e := address(resolve(base, attr(node, "href"))); e == nil {
			base = u
		}
	}
	seen := map[string]bool{}
	add := func(kind, label, link string) {
		u := resolve(base, link)
		if u == "" || seen[u] || len(out.Items) >= 3000 {
			return
		}
		v, _ := url.Parse(u)
		if label == "" {
			label = path.Base(v.Path)
			if label == "/" || label == "." {
				label = v.Host
			}
		}
		if kind == "链接" {
			switch strings.ToLower(path.Ext(v.Path)) {
			case ".png", ".webp", ".jpg", ".gif", ".jpeg", ".avif", ".bmp", ".svg":
				kind = "图片"
			case ".pdf", ".zip", ".docx", ".pptx", ".xlsx", ".rar", ".7z", ".epub", ".csv", ".txt":
				kind = "附件"
			case ".mp4", ".mp3", ".ogg", ".webm", ".wav":
				kind = "音视频"
			}
		}
		seen[u] = true
		out.Items = append(out.Items, item{kind, truncate(label), u})
	}
	if selector == "" && (strings.Contains(raw, "<rss") || strings.Contains(raw, "<feed")) {
		var feed struct {
			Title   string `xml:"title"`
			Channel struct {
				Title   string `xml:"title"`
				Entries []struct {
					Title string `xml:"title"`
					Link  string `xml:"link"`
				} `xml:"item"`
			} `xml:"channel"`
			Entries []struct {
				Title string `xml:"title"`
				Links []struct {
					Href string `xml:"href,attr"`
				} `xml:"link"`
			} `xml:"entry"`
		}
		if xml.Unmarshal([]byte(raw), &feed) == nil {
			out.Title = feed.Channel.Title
			if out.Title == "" {
				out.Title = feed.Title
			}
			for _, v := range feed.Channel.Entries {
				add("订阅", v.Title, v.Link)
			}
			for _, v := range feed.Entries {
				for _, l := range v.Links {
					add("订阅", v.Title, l.Href)
					break
				}
			}
			if len(out.Items) > 0 {
				for _, v := range out.Items {
					out.Text += v.Name + "\n"
					out.Markdown += "- [" + v.Name + "](" + v.URL + ")\n"
				}
				return out, nil
			}
		}
	}
	out.Title = truncate(textOf(first(root, "title")))
	if out.Title == "" {
		out.Title = truncate(textOf(first(root, "h1")))
	}
	if out.Title == "" {
		out.Title = "未命名网页"
	}
	walk(root, func(n *html.Node) bool {
		if n.Type != html.ElementNode {
			return true
		}
		switch n.Data {
		case "img", "source":
			kind := "图片"
			if n.Parent != nil && (n.Parent.Data == "audio" || n.Parent.Data == "video") {
				kind = "音视频"
			}
			for _, k := range []string{"data-original", "data-src", "data-lazy-src", "src"} {
				add(kind, attr(n, "alt"), attr(n, k))
			}
			for _, k := range []string{"srcset", "data-srcset"} {
				for _, x := range strings.Split(attr(n, k), ",") {
					if f := strings.Fields(x); len(f) > 0 {
						add(kind, attr(n, "alt"), f[0])
					}
				}
			}
		case "video", "audio":
			add("音视频", "", attr(n, "src"))
			add("图片", "", attr(n, "poster"))
		case "a":
			add("链接", textOf(n), attr(n, "href"))
		case "link":
			if strings.Contains(attr(n, "rel"), "stylesheet") {
				add("样式", "", attr(n, "href"))
			} else if attr(n, "as") == "font" {
				add("字体", "", attr(n, "href"))
			}
		case "meta":
			if attr(n, "property") == "og:image" {
				add("图片", "", attr(n, "content"))
			}
		}
		return true
	})
	body := first(root, "article")
	if body == nil {
		body = first(root, "main")
	}
	if body == nil {
		body = first(root, "body")
	}
	if selector != "" {
		if len(selector) > 240 {
			return out, fmt.Errorf("选择器过长")
		}
		sel, err := cascadia.Compile(selector)
		if err != nil {
			return out, fmt.Errorf("CSS 选择器格式有误")
		}
		nodes := cascadia.QueryAll(root, sel)
		if len(nodes) == 0 {
			return out, fmt.Errorf("选择器没有匹配到元素")
		}
		total := 0
		hasValue := false
		for _, n := range nodes {
			row := []string{}
			if len(cols) > 0 {
				for _, c := range cols {
					v := c.value(n, base)
					if v != "" {
						hasValue = true
					}
					row = append(row, v)
				}
			} else if n.Data == "tr" {
				for c := n.FirstChild; c != nil; c = c.NextSibling {
					if c.Data == "th" || c.Data == "td" {
						row = append(row, textOf(c))
					}
				}
			}
			if len(row) == 0 {
				link := n
				if n.Data != "a" {
					link = first(n, "a")
				}
				u := ""
				if link != nil {
					u = resolve(base, attr(link, "href"))
				}
				row = []string{textOf(n), u}
			}
			for _, s := range row {
				total += len(s)
			}
			if total > 4<<20 || len(out.Rows) >= 5000 {
				return out, fmt.Errorf("匹配结果过大，请缩小范围")
			}
			out.Rows = append(out.Rows, row)
		}
		if len(cols) > 0 && !hasValue {
			return out, fmt.Errorf("已找到 %d 行，但自定义列均为空，请检查列选择器和提取类型", len(nodes))
		}
	}
	var content, md strings.Builder
	var render func(*html.Node)
	render = func(n *html.Node) {
		if n == nil {
			return
		}
		if n.Type == html.TextNode {
			s := strings.Join(strings.Fields(n.Data), " ")
			if s != "" {
				content.WriteString(s + " ")
				md.WriteString(s + " ")
			}
			return
		}
		if n.Type != html.ElementNode || skip(n) {
			return
		}
		block := false
		switch n.Data {
		case "p", "br", "section", "article", "div", "tr", "blockquote", "pre", "li", "h1", "h2", "h3", "h4", "h5", "h6":
			block = true
			content.WriteByte('\n')
			md.WriteByte('\n')
		}
		if len(n.Data) == 2 && n.Data[0] == 'h' && n.Data[1] >= '1' && n.Data[1] <= '6' {
			md.WriteString(strings.Repeat("#", int(n.Data[1]-'0')) + " ")
		}
		if n.Data == "li" {
			md.WriteString("- ")
		}
		u := resolve(base, attr(n, "href"))
		if n.Data == "a" && u != "" {
			md.WriteString("[")
		}
		if n.Data == "img" {
			if src := resolve(base, attr(n, "src")); src != "" {
				md.WriteString("![" + attr(n, "alt") + "](" + src + ")")
			}
		}
		for c := n.FirstChild; c != nil; c = c.NextSibling {
			render(c)
		}
		if n.Data == "a" && u != "" {
			md.WriteString("](" + u + ")")
		}
		if block {
			content.WriteByte('\n')
			md.WriteByte('\n')
		}
	}
	render(body)
	lines := func(s string) string {
		a := []string{}
		for _, l := range strings.Split(s, "\n") {
			if v := strings.TrimSpace(l); v != "" {
				a = append(a, v)
			}
		}
		return strings.Join(a, "\n\n")
	}
	out.Text = lines(content.String())
	out.Markdown = lines(md.String())
	return out, nil
}
