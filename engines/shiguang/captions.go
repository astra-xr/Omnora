package main

import (
	"context"
	"encoding/json"
	"encoding/xml"
	"errors"
	"fmt"
	"html"
	"io"
	"net/url"
	"os"
	"strconv"
	"strings"
	"time"
)

func asset(ctx context.Context, raw, kind string) ([]byte, error) {
	if strings.HasPrefix(raw, "//") {
		raw = "https:" + raw
	}
	u, e := url.Parse(raw)
	if e != nil || u.User != nil || u.Port() != "" || u.Scheme != "https" && u.Scheme != "http" {
		return nil, errors.New("资源地址无效")
	}
	host := strings.ToLower(u.Hostname())
	if !strings.HasSuffix(host, ".hdslb.com") && !strings.HasSuffix(host, ".bilivideo.com") && !strings.HasSuffix(host, ".bilibili.com") && !strings.HasSuffix(host, ".biliimg.com") && !strings.HasSuffix(host, ".bilivideo.cn") {
		return nil, errors.New("没有可用的站内资源")
	}
	u.Scheme = "https"
	ctx, c := context.WithTimeout(ctx, 30*time.Second)
	defer c()
	res, e := get(ctx, u.String())
	if e != nil {
		return nil, e
	}
	defer res.Body.Close()
	if res.StatusCode != 200 || kind == "image" && !strings.HasPrefix(res.Header.Get("Content-Type"), "image/") {
		return nil, fmt.Errorf("资源不可用 HTTP %d", res.StatusCode)
	}
	b, e := io.ReadAll(io.LimitReader(res.Body, 16<<20))
	if e != nil || len(b) >= 16<<20 || len(b) == 0 {
		return nil, errors.New("资源为空、过大或不完整")
	}
	return b, nil
}

const assHeader = `[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Microsoft YaHei,42,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,2,0,2,30,30,45,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
`

func clock(sec float64, ass bool) string {
	n := int(sec*1000 + 0.5)
	if n < 0 {
		n = 0
	}
	if ass {
		return fmt.Sprintf("%d:%02d:%02d.%02d", n/3600000, n/60000%60, n/1000%60, n%1000/10)
	}
	return fmt.Sprintf("%02d:%02d:%02d,%03d", n/3600000, n/60000%60, n/1000%60, n%1000)
}

type line struct {
	From, To float64
	Content  string
}

func renderText(lines []line, format string, dan bool) []byte {
	var w strings.Builder
	if format == "ass" {
		w.WriteString(assHeader)
	}
	for i, l := range lines {
		t := strings.TrimSpace(html.UnescapeString(l.Content))
		switch format {
		case "txt":
			fmt.Fprintln(&w, t)
		case "srt":
			fmt.Fprintf(&w, "%d\n%s --> %s\n%s\n\n", i+1, clock(l.From, false), clock(l.To, false), t)
		case "ass":
			t = strings.NewReplacer("{", "｛", "}", "｝", "\\", "＼", "\r", "", "\n", `\N`).Replace(t)
			if dan {
				y := 50 + (i%16)*52
				t = fmt.Sprintf(`{\an7\move(1920,%d,-%d,%d)}`, y, len([]rune(t))*45, y) + t
			}
			fmt.Fprintf(&w, "Dialogue: 0,%s,%s,Default,,0,0,0,,%s\n", clock(l.From, true), clock(l.To, true), t)
		}
	}
	return []byte(w.String())
}
func caption(ctx context.Context, v video, p int, format, out string, dan bool) error {
	if dy(v.Bvid) {
		return errors.New("此项仅支持 B 站")
	}
	ctx, c := context.WithTimeout(ctx, 30*time.Second)
	defer c()
	cid := v.Pages[p-1].Cid
	var lines []line
	if dan {
		b, e := asset(ctx, fmt.Sprintf("https://comment.bilibili.com/%d.xml", cid), "xml")
		if e != nil {
			return e
		}
		var x struct {
			D []struct {
				P string `xml:"p,attr"`
				T string `xml:",chardata"`
			} `xml:"d"`
		}
		if xml.Unmarshal(b, &x) != nil || len(x.D) == 0 {
			return errors.New("未取得可用弹幕")
		}
		if format == "xml" {
			return os.WriteFile(out, b, 0600)
		}
		for _, d := range x.D {
			sec, _ := strconv.ParseFloat(strings.Split(d.P, ",")[0], 64)
			lines = append(lines, line{sec, sec + 7, d.T})
		}
	} else {
		var x struct {
			Subtitle struct {
				Subtitles []struct {
					URL string `json:"subtitle_url"`
				}
			}
		}
		if e := query(ctx, fmt.Sprintf("/x/player/v2?bvid=%s&cid=%d", v.Bvid, cid), &x); e != nil {
			return e
		}
		if len(x.Subtitle.Subtitles) == 0 {
			return errors.New("无公开字幕")
		}
		b, e := asset(ctx, x.Subtitle.Subtitles[0].URL, "json")
		if e != nil {
			return e
		}
		var s struct{ Body []line }
		if json.Unmarshal(b, &s) != nil || len(s.Body) == 0 {
			return errors.New("字幕为空或格式不支持")
		}
		lines = s.Body
	}
	return os.WriteFile(out, renderText(lines, format, dan), 0600)
}
