package douyin

import (
	"bytes"
	"encoding/json"
	"fmt"
	"html"
	"net/url"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"unicode"
)

var (
	links     = regexp.MustCompile(`(?i)https?://[^\s\p{Z}\x{85}\x{200b}|<>"'，。；！、【】（）《》“”‘’]+`)
	adjacent  = regexp.MustCompile(`(?i)[,;](https?://)`)
	idPath    = regexp.MustCompile(`^/(?:share/)?(?:video|note)/([0-9]{8,22})(?:/|$)`)
	numberID  = regexp.MustCompile(`^[0-9]{8,22}$`)
	shortPath = regexp.MustCompile(`^/[a-zA-Z0-9_-]{2,96}/?$`)
	router    = regexp.MustCompile(`(?:window\.)?_(?:ROUTER_DATA|SSR_HYDRATED_DATA)\s*=\s*`)
	render    = regexp.MustCompile(`(?is)<script\b[^>]{0,800}\bid=["'](?:RENDER_DATA|__NEXT_DATA__)["'][^>]*>(.*?)</script>`)
	quality   = regexp.MustCompile(`(?i)([0-9]{3,4})p`)
)

type input struct{ URL, ID string }

func shortHost(h string) bool { return h == "v.douyin.com" || h == "v.iesdouyin.com" }
func siteHost(h string) bool {
	switch strings.ToLower(h) {
	case "douyin.com", "www.douyin.com", "m.douyin.com", "www.iesdouyin.com", "iesdouyin.com", "m.iesdouyin.com", "v.douyin.com", "v.iesdouyin.com", "www.amemv.com":
		return true
	}
	return false
}
func webURL(u *url.URL) bool {
	return u != nil && u.User == nil && u.Port() == "" && (u.Scheme == "https" || u.Scheme == "http")
}
func siteURL(u *url.URL) bool { return webURL(u) && siteHost(u.Hostname()) }
func extractID(u *url.URL) string {
	if !siteURL(u) {
		return ""
	}
	if m := idPath.FindStringSubmatch(u.Path); m != nil {
		return m[1]
	}
	for _, k := range []string{"modal_id", "aweme_id", "item_id", "itemId", "vid"} {
		if id := u.Query().Get(k); numberID.MatchString(id) {
			return id
		}
	}
	return ""
}
func desktop(id string) string { return "https://www.douyin.com/video/" + id }
func share(id string) string   { return "https://www.iesdouyin.com/share/video/" + id + "/" }
func extractInputs(s string) []input {
	var out []input
	seen := map[string]bool{}
	// Commas and semicolons inside a URL can also be part of its query.
	text := adjacent.ReplaceAllString(html.UnescapeString(s), " $1")
	for _, v := range links.FindAllString(text, -1) {
		u, e := url.Parse(strings.TrimRight(v, ".,;:!?)]}"))
		if e != nil || !siteURL(u) {
			continue
		}
		id := extractID(u)
		var link string
		if id != "" {
			link = desktop(id)
		} else if h := strings.ToLower(u.Hostname()); shortHost(h) {
			if p := shortPath.FindString(u.Path); p != "" {
				link = "https://" + h + strings.TrimSuffix(p, "/") + "/"
			}
		}
		if link != "" && !seen[link] {
			out = append(out, input{link, id})
			seen[link] = true
		}
	}
	return out
}

// Only accept first-party playback endpoints or the video CDN families they use.
func mediaHost(h string) bool {
	h = strings.ToLower(h)
	for _, d := range []string{"douyin.com", "iesdouyin.com", "douyinvod.com", "douyinpic.com", "douyinstatic.com", "douyinvideo.com", "douyin-cdn.com", "douyinvod.net", "amemv.com", "snssdk.com", "bytecdn.cn", "bytecdn.com", "byteimg.com", "bytedance.com", "bytedance.net", "bytedvod.com", "ixigua.com", "ixiguavideo.com", "pstatp.com", "zjcdn.com", "volccdn.com", "toutiaovod.com", "toutiao.com", "bdxiguaimg.com", "bytegoofy.com", "bytefcdn.com"} {
		if h == d || strings.HasSuffix(h, "."+d) {
			return true
		}
	}
	return false
}
func cleanMedia(s string) string {
	s = strings.TrimSpace(s)
	if strings.HasPrefix(s, "//") {
		s = "https:" + s
	}
	u, e := url.Parse(s)
	if e != nil || !webURL(u) || !mediaHost(u.Hostname()) || len(s) > 16384 {
		return ""
	}
	p := strings.ToLower(u.Path)
	for _, k := range []string{"playwm", "watermark", "/download/", "/downloadwm", "/audio/", "/music/", "/live/", "/image/", "/tos-cn-i-", ".mp3", ".m3u8", ".mpd", ".m4s", ".m4a", ".webm"} {
		if strings.Contains(p, k) {
			return ""
		}
	}
	for k, vs := range u.Query() {
		k = strings.ToLower(k)
		for _, v := range vs {
			v = strings.ToLower(v)
			switch k {
			case "wm", "watermark", "water_mark", "is_watermark", "has_watermark", "logo_type", "add_watermark", "is_watermark_video":
				if v != "" && v != "0" && v != "false" && v != "none" {
					return ""
				}
			case "mime_type", "mediatype", "media_type", "file_type":
				if strings.Contains(v, "audio") || strings.Contains(v, "image") {
					return ""
				}
			case "video_type", "play_type", "source", "ratio":
				if strings.Contains(v, "watermark") || v == "playwm" || v == "download" {
					return ""
				}
			}
		}
	}
	u.Scheme = "https"
	u.Fragment = ""
	return u.String()
}

type candidate struct {
	URL                 string
	Width, Height, Rate int
	Codec               string
}
type clip struct {
	Title, Author                string
	Sources                      []candidate
	Unavailable, Gallery, Marked bool
}

func (c *clip) add(s candidate) {
	s.URL = cleanMedia(s.URL)
	if s.URL == "" {
		return
	}
	for i, a := range c.Sources {
		if a.URL == s.URL {
			if s.score() > a.score() {
				c.Sources[i] = s
			}
			return
		}
	}
	if len(c.Sources) < 80 {
		c.Sources = append(c.Sources, s)
	}
}
func (s candidate) score() int64 {
	pix := int64(max(0, min(s.Width, 16384))) * int64(max(0, min(s.Height, 16384)))
	if pix == 0 {
		if m := quality.FindStringSubmatch(s.URL); m != nil {
			v, _ := strconv.Atoi(m[1])
			pix = int64(v * v * 16 / 9)
		}
	}
	return pix*100000000 + int64(max(0, min(s.Rate, 99999999)))
}
func (c *clip) rank() {
	sort.SliceStable(c.Sources, func(i, j int) bool { return c.Sources[i].score() > c.Sources[j].score() })
}

type dict = map[string]any

func get(d dict, ks ...string) any {
	for _, k := range ks {
		if x, ok := d[k]; ok && x != nil {
			return x
		}
	}
	return nil
}
func str(d dict, ks ...string) string {
	switch v := get(d, ks...).(type) {
	case string:
		return v
	case json.Number:
		return v.String()
	}
	return ""
}
func obj(d dict, ks ...string) dict  { x, _ := get(d, ks...).(dict); return x }
func arr(d dict, ks ...string) []any { x, _ := get(d, ks...).([]any); return x }
func num(d dict, ks ...string) int   { n, _ := strconv.Atoi(str(d, ks...)); return n }
func truth(x any) bool {
	switch fmt.Sprint(x) {
	case "true", "1":
		return true
	}
	return false
}
func tidy(s string, n int) string {
	s = strings.Join(strings.FieldsFunc(s, func(r rune) bool { return unicode.IsSpace(r) || unicode.IsControl(r) || unicode.Is(unicode.Cf, r) }), " ")
	if a := []rune(s); len(a) > n {
		return string(a[:n])
	}
	return s
}
func flagged(d dict) bool {
	for _, k := range []string{"watermark", "has_watermark", "hasWatermark", "is_watermark", "isWatermark", "is_watermark_video", "is_drm", "isDrm", "is_encrypted", "isEncrypted"} {
		if truth(d[k]) {
			return true
		}
	}
	return false
}
func (c *clip) readItem(d dict) {
	if len(arr(d, "images")) > 0 {
		c.Gallery = true
		return
	}
	// A disabled in-app download button says nothing about the availability
	// of this item's regular playback stream. Check playback separately.
	if status := obj(d, "status"); truth(get(status, "is_private", "isPrivate")) || truth(get(status, "is_delete", "isDelete")) {
		c.Unavailable = true
		return
	}
	if v := obj(d, "video"); v != nil {
		c.Title = tidy(str(d, "desc", "title", "caption"), 120)
		c.Author = tidy(str(obj(d, "author"), "nickname", "nickName"), 48)
		// On the web client has_watermark can describe the distinct download_addr.
		// Exclude its URLs and never construct a new URL by rewriting a marked one.
		reject := map[string]bool{}
		for _, key := range []string{"download_addr", "downloadAddr", "download_suffix_logo_addr", "downloadSuffixLogoAddr"} {
			for _, raw := range arr(obj(v, key), "url_list", "urlList", "UrlList") {
				if s, ok := raw.(string); ok {
					reject[cleanMedia(s)] = true
				}
			}
		}
		for _, key := range []string{"is_drm", "isDrm", "is_encrypted", "isEncrypted", "is_watermark", "isWatermark", "watermark"} {
			if truth(v[key]) {
				c.Marked = true
				return
			}
		}
		ambiguous := len(reject) == 0 && (truth(v["has_watermark"]) || truth(v["hasWatermark"]))
		w, h := num(v, "width"), num(v, "height")
		add := func(m dict, variant bool) {
			if (variant && flagged(m)) || truth(get(m, "is_dash", "isDash")) || (variant && strings.Contains(strings.ToLower(str(m, "format")), "dash")) {
				return
			}
			for _, key := range []string{"play_addr", "playAddr", "play_addr_h264", "playAddrH264", "play_addr_265", "playAddr265", "play_addr_bytevc1", "playAddrBytevc1", "play_api", "playApi"} {
				a := obj(m, key)
				if flagged(a) {
					continue
				}
				urls := arr(a, "url_list", "urlList", "UrlList")
				dash := false
				for _, val := range urls {
					if s, ok := val.(string); ok && strings.Contains(s, "/play/dash/") {
						dash = true
					}
				}
				if dash {
					continue
				}
				if t := str(m, key); t != "" {
					urls = append(urls, t)
				}
				if vs := arr(m, key); len(vs) > 0 {
					urls = append(urls, vs...)
				}
				ww, hh := num(a, "width", "Width"), num(a, "height", "Height")
				if ww <= 0 || hh <= 0 {
					ww, hh = num(m, "width"), num(m, "height")
				}
				if ww <= 0 || hh <= 0 {
					ww, hh = w, h
				}
				for _, raw := range urls {
					if s, ok := raw.(string); ok {
						if strings.Contains(strings.ToLower(s), "playwm") || reject[cleanMedia(s)] {
							c.Marked = true
							continue
						}
						codec := ""
						if strings.Contains(strings.ToLower(key), "h264") || (variant && get(m, "is_h265", "isH265", "is_bytevc1") != nil && !truth(get(m, "is_h265", "isH265")) && !truth(get(m, "is_bytevc1", "isBytevc1"))) {
							codec = "H.264"
						}
						if strings.Contains(key, "265") || truth(get(m, "is_h265", "isH265")) && codec == "" {
							codec = "H.265"
						}
						c.add(candidate{s, ww, hh, num(m, "bit_rate", "bitRate", "bitrate"), codec})
					}
				}
			}
		}
		for _, a := range arr(v, "bit_rate", "bitRate", "bitRateList") {
			if x, ok := a.(dict); ok {
				add(x, true)
			}
		}
		// A missing download_addr must not hide separate, unmarked variants.
		if ambiguous {
			c.Marked = true
		} else {
			add(v, false)
		}
	}
}
func decodeJSON(b []byte) any {
	dec := json.NewDecoder(bytes.NewReader(b))
	dec.UseNumber()
	var v any
	if dec.Decode(&v) != nil {
		return nil
	}
	return v
}
func parseDetail(data []byte, id string) clip {
	// Never select recommendations from the same page. Keep 19-digit IDs as strings.
	var c clip
	budget := 60000
	var walk func(any, int)
	walk = func(v any, level int) {
		if level > 24 || budget <= 0 {
			return
		}
		budget--
		switch x := v.(type) {
		case dict:
			k := str(x, "aweme_id", "awemeId", "item_id", "itemId", "group_id", "groupId", "id")
			if k == id && id != "" && (obj(x, "video") != nil || len(arr(x, "images")) > 0) {
				c.readItem(x)
				return
			}
			for _, v := range x {
				walk(v, level+1)
			}
		case []any:
			for _, v := range x {
				walk(v, level+1)
			}
		case string:
			if level < 6 && len(x) > 50 && strings.HasPrefix(x, "{") && strings.Contains(x, id) {
				walk(decodeJSON([]byte(x)), level+1)
			}
		}
	}
	walk(decodeJSON(data), 0)
	c.rank()
	return c
}
func parsePage(data []byte, id string) clip {
	var best clip
	use := func(b []byte) {
		c := parseDetail(b, id)
		if c.Unavailable || c.Gallery || (!best.Unavailable && !best.Gallery && (len(c.Sources) > len(best.Sources) || len(best.Sources) == 0)) {
			best = c
		}
	}
	for _, ix := range router.FindAllIndex(data, 6) {
		use(data[ix[1]:])
	}
	for _, m := range render.FindAllSubmatch(data, 6) {
		raw := strings.TrimSpace(html.UnescapeString(string(m[1])))
		if strings.HasPrefix(raw, "%") {
			raw, _ = url.PathUnescape(raw)
		}
		use([]byte(raw))
	}
	return best
}
