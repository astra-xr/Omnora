package douyin

import (
	"context"
	_ "embed"
	"encoding/base64"
	"encoding/json"
	"errors"
	"net/url"
	"strings"
	"sync"
	"time"
	"unicode/utf8"
)

//go:embed search_dom.js
var inspectSearch string

const searchLimit = 100

type hit struct {
	ID, Title, Author, Cover string
	Seconds                  int
}

func (h *hit) fillMissing(item hit) {
	if h.Cover == "" {
		h.Cover = item.Cover
	}
	if h.Author == "" {
		h.Author = item.Author
	}
	if h.Seconds == 0 {
		h.Seconds = item.Seconds
	}
	if h.Title == "" {
		h.Title = item.Title
	}
}

type results struct {
	Seq           int
	Keyword, Note string
	Live          bool
	Items         []hit
	atLimit       bool // The browser closes automatically, but the last covers are still wanted.
}
type finder struct {
	mu     sync.Mutex
	state  results
	cancel context.CancelFunc
	more   chan struct{}
	wg     sync.WaitGroup
}

func (f *finder) snapshot() results {
	f.mu.Lock()
	defer f.mu.Unlock()
	r := f.state
	r.Items = append([]hit(nil), r.Items...)
	return r
}
func (f *finder) stop() {
	f.mu.Lock()
	defer f.mu.Unlock()
	if f.cancel != nil {
		f.cancel()
		f.cancel = nil
	}
	f.state.Live = false
	f.state.atLimit = false
	if f.state.Keyword != "" {
		f.state.Note = "搜索已停止，已加载的结果仍可选择"
	}
}
func (f *finder) load() error {
	f.mu.Lock()
	defer f.mu.Unlock()
	if !f.state.Live {
		return errors.New("搜索窗口已关闭，请重新搜索")
	}
	select {
	case f.more <- struct{}{}:
	default:
	}
	return nil
}
func (f *finder) start(exe, keyword string) error {
	keyword = strings.TrimSpace(keyword)
	if keyword == "" || utf8.RuneCountInString(keyword) > 80 || keyword == "." || keyword == ".." {
		return errors.New("请输入 1 至 80 个字符的关键词")
	}
	if exe == "" {
		return errors.New("搜索需要 Edge、Chrome 或 Chromium")
	}
	f.mu.Lock()
	defer f.mu.Unlock()
	if f.cancel != nil {
		f.cancel()
	}
	seq := f.state.Seq + 1
	f.state = results{Seq: seq, Keyword: keyword, Live: true, Note: "正在打开抖音搜索窗口…"}
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Minute)
	f.cancel = cancel
	f.more = make(chan struct{}, 1)
	more := f.more
	f.wg.Add(1)
	go func() {
		defer f.wg.Done()
		defer cancel()
		msg := f.run(ctx, seq, exe, keyword, more)
		f.mu.Lock()
		defer f.mu.Unlock()
		if seq == f.state.Seq && f.state.Live {
			f.state.Live = false
			f.state.Note = msg
		}
	}()
	return nil
}
func coverURL(s string) string {
	if strings.HasPrefix(s, "//") {
		s = "https:" + s
	}
	u, e := url.Parse(s)
	if e != nil || !webURL(u) || u.Scheme != "https" || len(s) > 3000 {
		return ""
	}
	for _, suffix := range []string{".douyinpic.com", ".byteimg.com", ".douyinstatic.com", ".douyinvod.com", ".pstatp.com", ".zjcdn.com"} {
		if strings.HasSuffix(strings.ToLower(u.Hostname()), suffix) {
			return u.String()
		}
	}
	return ""
}
func (f *finder) merge(seq int, items []hit, note string) int {
	f.mu.Lock()
	defer f.mu.Unlock()
	if f.state.Seq != seq || !f.state.Live {
		return -1
	}
	s := &f.state
	if note != "" {
		s.Note = note
	}
	for _, item := range items {
		if !numberID.MatchString(item.ID) {
			continue
		}
		item.Title = tidy(item.Title, 150)
		item.Author = tidy(item.Author, 48)
		item.Cover = coverURL(item.Cover)
		if item.Seconds < 0 || item.Seconds > 86400 {
			item.Seconds = 0
		}
		found := false
		for i := range s.Items {
			old := &s.Items[i]
			if old.ID != item.ID {
				continue
			}
			found = true
			old.fillMissing(item)
			break
		}
		if !found && len(s.Items) < searchLimit {
			s.Items = append(s.Items, item)
		}
	}
	s.atLimit = len(s.Items) == searchLimit
	return len(s.Items)
}
func searchEndpoint(raw, word string) bool {
	u, e := url.Parse(raw)
	if e != nil || !siteURL(u) || u.Scheme != "https" {
		return false
	}
	if v := u.Query().Get("keyword"); v != "" && v != word {
		return false
	}
	switch strings.TrimRight(u.Path, "/") {
	case "/aweme/v1/web/search/item", "/aweme/v1/web/general/search/single", "/aweme/v1/web/search/video":
		return true
	}
	return false
}
func isSearchAd(d dict) bool {
	return truth(d["is_ad"]) || truth(d["isAd"]) || truth(d["is_ads"]) || truth(d["isAds"])
}

func parseResults(raw []byte) []hit {
	root, _ := decodeJSON(raw).(dict)
	var out []hit
	byID := make(map[string]int)
	for _, key := range []string{"data", "aweme_list", "items"} {
		for _, v := range arr(root, key) {
			d, _ := v.(dict)
			if isSearchAd(d) {
				continue
			}
			if x := obj(d, "aweme_info", "awemeInfo"); x != nil {
				if isSearchAd(x) {
					continue
				}
				d = x
			}
			video := obj(d, "video")
			if video == nil || len(arr(d, "images")) > 0 {
				continue
			}
			id := str(d, "aweme_id", "awemeId")
			if !numberID.MatchString(id) {
				continue
			}
			a := hit{ID: id, Title: str(d, "desc", "title"), Author: str(obj(d, "author"), "nickname"), Seconds: num(video, "duration") / 1000}
			for _, k := range []string{"cover", "origin_cover", "originCover"} {
				for _, v := range arr(obj(video, k), "url_list", "urlList") {
					s, _ := v.(string)
					if u := coverURL(s); u != "" {
						a.Cover = u
						break
					}
				}
				if a.Cover != "" {
					break
				}
			}
			if i, exists := byID[id]; exists {
				out[i].fillMissing(a)
				continue
			}
			byID[id] = len(out)
			out = append(out, a)
			if len(out) >= searchLimit {
				return out
			}
		}
	}
	return out
}

func (f *finder) run(ctx context.Context, seq int, exe, word string, more <-chan struct{}) string {
	b, e := openBrowser(ctx, exe)
	if e != nil {
		return "搜索窗口启动失败，请检查 Edge 或 Chrome"
	}
	defer b.close()
	closed := "搜索窗口已关闭，已加载的结果仍可选择"
	target := "https://www.douyin.com/search/" + url.PathEscape(word) + "?type=video"
	nav, e := b.send("Page.navigate", dict{"url": target}, b.session)
	if e != nil {
		return closed
	}
	wordJSON, _ := json.Marshal(word)
	expr := "(" + inspectSearch + ")(" + string(wordJSON) + ","
	pending := map[string]bool{}
	bodies := map[int]bool{}
	probe := 0
	scroll := false
	count := 0
	started := time.Now()
	changed := started
	tick := time.NewTicker(1300 * time.Millisecond)
	defer tick.Stop()
	for {
		select {
		case <-ctx.Done():
			return "搜索窗口已超时，已加载的结果仍可选择"
		case <-more:
			scroll = true
			changed = time.Now()
			f.merge(seq, nil, "正在加载更多视频…")
		case <-tick.C:
			if probe == 0 {
				flag := "false"
				if scroll {
					flag = "true"
					scroll = false
				}
				probe, e = b.send("Runtime.evaluate", dict{"expression": expr + flag + ")", "returnByValue": true}, b.session)
				if e != nil {
					return closed
				}
			}
		case m, ok := <-b.events:
			if !ok {
				return closed
			}
			if m.Method == "Target.detachedFromTarget" {
				var t struct{ SessionID string }
				json.Unmarshal(m.Params, &t)
				if t.SessionID == b.session {
					return closed
				}
			}
			if m.SessionID != b.session {
				continue
			}
			var items []hit
			note := ""
			switch {
			case m.ID == nav:
				var v struct{ ErrorText string }
				json.Unmarshal(m.Result, &v)
				if m.Error != nil || v.ErrorText != "" && v.ErrorText != "net::ERR_ABORTED" {
					return "无法打开抖音搜索，请检查网络后重试"
				}
				note = "正在等待抖音返回视频…"
			case m.Method == "Network.responseReceived":
				var v struct {
					RequestID string
					Response  struct {
						URL    string
						Status int
					}
				}
				json.Unmarshal(m.Params, &v)
				if v.Response.Status == 200 && searchEndpoint(v.Response.URL, word) {
					pending[v.RequestID] = true
				}
				continue
			case m.Method == "Network.loadingFailed" || m.Method == "Network.loadingFinished":
				var v struct{ RequestID string }
				json.Unmarshal(m.Params, &v)
				if pending[v.RequestID] && m.Method == "Network.loadingFinished" {
					n, e := b.send("Network.getResponseBody", dict{"requestId": v.RequestID}, b.session)
					if e != nil {
						return closed
					}
					bodies[n] = true
				}
				delete(pending, v.RequestID)
				continue
			case bodies[m.ID]:
				delete(bodies, m.ID)
				var v struct {
					Body          string
					Base64Encoded bool
				}
				json.Unmarshal(m.Result, &v)
				raw := []byte(v.Body)
				if v.Base64Encoded {
					raw, _ = base64.StdEncoding.DecodeString(v.Body)
				}
				if len(raw) <= 8<<20 {
					items = parseResults(raw)
				}
			case probe != 0 && m.ID == probe:
				probe = 0
				var v struct {
					Result struct {
						Value struct {
							Items              []hit
							Gate, Empty, Other bool
						}
					}
				}
				if json.Unmarshal(m.Result, &v) != nil {
					continue
				}
				d := v.Result.Value
				items = d.Items
				switch {
				case d.Gate:
					note = "请在抖音窗口完成验证或登录，随后自动继续"
				case d.Other:
					note = "请在抖音窗口返回原来的搜索结果页"
				case d.Empty && count == 0:
					note = "没有找到相关视频，请更换关键词"
				case count == 0 && time.Since(started) > 12*time.Second:
					note = "还没有读到视频，请检查抖音窗口，必要时验证或刷新"
				case count > 0 && time.Since(changed) > 9*time.Second:
					note = "可加载更多，或在抖音窗口向下滚动"
				case count > 0:
					note = "勾选需要的视频，点击下载所选"
				default:
					note = "正在读取搜索结果…"
				}
			default:
				continue
			}
			n := f.merge(seq, items, note)
			if n < 0 {
				return closed
			}
			if n >= searchLimit {
				return "已加载 100 条视频，达到本次搜索上限"
			}
			if n > count {
				count = n
				changed = time.Now()
			}
		}
	}
}
func (f *finder) selected(seq int, ids []string) ([]hit, error) {
	r := f.snapshot()
	if seq != r.Seq {
		return nil, errors.New("搜索结果已更新，请重新选择")
	}
	if len(ids) == 0 || len(ids) > searchLimit {
		return nil, errors.New("请选择 1 至 100 条视频")
	}
	allowed := map[string]hit{}
	for _, a := range r.Items {
		allowed[a.ID] = a
	}
	var out []hit
	for _, id := range ids {
		h, ok := allowed[id]
		if !ok {
			return nil, errors.New("选项不在当前结果中或已重复")
		}
		out = append(out, h)
		delete(allowed, id)
	}
	return out, nil
}
