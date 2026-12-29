package douyin

import (
	"bufio"
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"net/url"
	"os"
	"os/exec"
	"strings"
	"time"
)

// Only the separate, temporary playback window is automated. Its CDP connection is
// a pair of inherited pipes, not a TCP port. Never import or export browser cookies.
type engine struct {
	cmd         *exec.Cmd
	dir         string
	read, write *os.File
	ended, stop chan struct{}
	events      chan message
	seq         int
	session, ua string
}
type message struct {
	ID                int
	SessionID, Method string
	Result, Params    json.RawMessage
	Error             *struct{ Message string }
}

var errWindow = errors.New("抖音窗口已关闭或连接失败，请重试")

func startEngine(ctx context.Context, exe string) (*engine, error) {
	dir, e := os.MkdirTemp("", "Shiguang-player-")
	if e != nil {
		return nil, e
	}
	ok := false
	defer func() {
		if !ok {
			os.RemoveAll(dir)
		}
	}()
	r, w, e := os.Pipe()
	if e != nil {
		return nil, e
	}
	defer r.Close()
	from, to, e := os.Pipe()
	if e != nil {
		w.Close()
		return nil, e
	}
	defer to.Close()
	args := []string{"--user-data-dir=" + dir, "--no-first-run", "--no-default-browser-check", "--disable-sync", "--disable-background-networking", "--disable-component-update", "--disable-default-apps", "--disable-breakpad", "--disable-features=AutofillServerCommunication,PasswordManagerOnboarding", "--disable-background-mode", "--disable-extensions", "--remote-debugging-pipe", "--window-size=1024,760", "--mute-audio"}
	if strings.HasSuffix(strings.ToLower(exe), "msedge.exe") {
		args = append(args, "--inprivate")
	} else {
		args = append(args, "--incognito")
	}
	cmd := exec.Command(exe, args...)
	if e = attachPipes(cmd, r, to); e != nil {
		w.Close()
		from.Close()
		return nil, e
	}
	cmd.Args = append(cmd.Args, "about:blank")
	if e = cmd.Start(); e != nil {
		w.Close()
		from.Close()
		return nil, e
	}
	r.Close()
	to.Close()
	b := &engine{cmd: cmd, dir: dir, read: from, write: w, ended: make(chan struct{}), stop: make(chan struct{}), events: make(chan message, 96)}
	go func() { cmd.Wait(); close(b.ended) }()
	go b.readLoop()
	ok = true
	initCtx, cancel := context.WithTimeout(ctx, 19*time.Second)
	defer cancel()
	if err := b.init(initCtx); err != nil {
		b.close()
		return nil, err
	}
	return b, nil
}
func (b *engine) readLoop() {
	defer close(b.events)
	scanner := bufio.NewScanner(b.read)
	scanner.Buffer(make([]byte, 64<<10), 24<<20)
	scanner.Split(func(data []byte, atEOF bool) (int, []byte, error) {
		for i, c := range data {
			if c == 0 {
				return i + 1, data[:i], nil
			}
		}
		return 0, nil, nil
	})
	for scanner.Scan() {
		var m message
		if json.Unmarshal(scanner.Bytes(), &m) != nil {
			continue
		}
		if m.ID == 0 && m.Method != "Network.responseReceived" && m.Method != "Network.loadingFinished" && m.Method != "Network.loadingFailed" && m.Method != "Target.detachedFromTarget" {
			continue
		}
		select {
		case b.events <- m:
		case <-b.stop:
			return
		}
	}
}
func (b *engine) send(method string, p dict, session string) (int, error) {
	b.seq++
	if p == nil {
		p = dict{}
	}
	m := dict{"id": b.seq, "method": method, "params": p}
	if session != "" {
		m["sessionId"] = session
	}
	data, e := json.Marshal(m)
	if e != nil {
		return 0, e
	}
	if _, e = b.write.Write(append(data, 0)); e != nil {
		return 0, errWindow
	}
	return b.seq, nil
}
func (b *engine) call(ctx context.Context, method string, p dict, session string, dst any) error {
	n, e := b.send(method, p, session)
	if e != nil {
		return e
	}
	for {
		select {
		case <-ctx.Done():
			return ctx.Err()
		case m, ok := <-b.events:
			if !ok {
				return errWindow
			}
			if m.ID != n {
				continue
			}
			if m.Error != nil {
				return errWindow
			}
			if dst != nil {
				return json.Unmarshal(m.Result, dst)
			}
			return nil
		}
	}
}
func (b *engine) init(ctx context.Context) error {
	var ver struct{ UserAgent string }
	if err := b.call(ctx, "Browser.getVersion", nil, "", &ver); err != nil {
		return err
	}
	b.ua = ver.UserAgent
	var page string
	attempts := 0
	for page == "" {
		attempts++
		if attempts == 10 {
			var tab struct{ TargetID string }
			if err := b.call(ctx, "Target.createTarget", dict{"url": "about:blank"}, "", &tab); err != nil {
				return err
			}
			page = tab.TargetID
			if page != "" {
				break
			}
		}
		var res struct {
			TargetInfos []struct{ Type, TargetID, URL string }
		}
		if err := b.call(ctx, "Target.getTargets", nil, "", &res); err != nil {
			return err
		}
		for _, v := range res.TargetInfos {
			if v.Type == "page" && (v.URL == "about:blank" || v.URL == "") {
				page = v.TargetID
				break
			}
		}
		if page == "" {
			select {
			case <-time.After(150 * time.Millisecond):
			case <-ctx.Done():
				return ctx.Err()
			}
		}
	}
	var session struct{ SessionID string }
	if e := b.call(ctx, "Target.attachToTarget", dict{"targetId": page, "flatten": true}, "", &session); e != nil {
		return e
	}
	b.session = session.SessionID
	return b.call(ctx, "Network.enable", dict{"maxTotalBufferSize": 32 << 20, "maxResourceBufferSize": 8 << 20}, b.session, nil)
}
func (b *engine) close() {
	if b == nil {
		return
	}
	close(b.stop)
	b.send("Browser.close", nil, "")
	b.write.Close()
	select {
	case <-b.ended:
	case <-time.After(3 * time.Second):
		b.cmd.Process.Kill()
		select {
		case <-b.ended:
		case <-time.After(time.Second):
		}
	}
	b.read.Close()
	for i := 0; i < 8; i++ {
		if os.RemoveAll(b.dir) == nil {
			return
		}
		time.Sleep(200 * time.Millisecond)
	}
}
func (b *engine) alive() bool {
	if b == nil {
		return false
	}
	select {
	case <-b.ended:
		return false
	default:
		return true
	}
}

const inspectPage = `(()=>{
 if(!['www.douyin.com','www.iesdouyin.com','m.douyin.com','www.amemv.com','douyin.com','iesdouyin.com'].includes(location.hostname))return {};
 const text=(document.body?.innerText||'').slice(0,6000);
 const item=document.querySelector('[data-e2e="player-container"] video');
 const src=item?.currentSrc || item?.src || '';
 const path=location.pathname;
 return {
 link:location.origin+path+(new URLSearchParams(location.search).has('modal_id')?'?modal_id='+new URLSearchParams(location.search).get('modal_id'):''),
 title:document.title.replace(/\s*-\s*抖音\s*$/,'').trim().slice(0,150),
 url:item && item.videoWidth>0 && item.readyState>=2 && !item.paused && src.startsWith('https:') ? src : '',
 width:item?.videoWidth || 0,height:item?.videoHeight || 0,
 gated:/完成验证|请先登录|登录后观看|登录后即可|安全验证|请拖动滑块/.test(text+document.title),
 denied:/作品已删除|视频已删除|该作品不存在|该视频不存在|该作品暂时无法查看|作品已设为私密|无权查看该作品|作品已下架/.test(text)
 };
})()`

type pageInfo struct {
	Link, Title, URL string
	Width, Height    int
	Gated, Denied    bool
}

func detailURL(raw string) bool {
	u, e := url.Parse(raw)
	if e != nil || !siteURL(u) || u.Scheme != "https" {
		return false
	}
	p := strings.TrimSuffix(u.Path, "/")
	return strings.HasSuffix(p, "/aweme/detail") || strings.HasSuffix(p, "/aweme/iteminfo")
}
func (b *engine) resolve(ctx context.Context, in input, report func(string)) (string, clip, error) {
	target, id := in.URL, in.ID
	if id != "" {
		target = desktop(id)
	}
	nav, err := b.send("Page.navigate", dict{"url": target}, b.session)
	if err != nil {
		return id, clip{}, err
	}
	started := time.Now()
	tick := time.NewTicker(1100 * time.Millisecond)
	defer tick.Stop()
	limit := time.NewTimer(100 * time.Second)
	defer limit.Stop()
	pending := map[string]bool{}
	bodies := map[int]bool{}
	var probe int
	var page pageInfo
	var waiting, marked, navigated bool
	var lastURL string
	var deferred []byte
	for {
		select {
		case <-ctx.Done():
			return id, clip{}, ctx.Err()
		case <-limit.C:
			if marked {
				return id, clip{}, errors.New("仅发现带水印或不支持的播放源，已跳过")
			}
			return id, clip{}, errors.New("未获取到可用的 MP4，请确认能在抖音窗口播放后重试")
		case <-tick.C:
			if time.Since(started) > 12*time.Second && !waiting {
				waiting = true
				report("等待抖音加载，请在弹出窗口中检查播放或完成验证")
			}
			if time.Since(started) > 48*time.Second && !page.Gated {
				if marked {
					return id, clip{}, errors.New("未找到独立的无水印播放源，已跳过")
				}
				return id, clip{}, errors.New("未获取可用播放源，请确认作品可播放后重试")
			}
			if probe == 0 && navigated {
				probe, err = b.send("Runtime.evaluate", dict{"expression": inspectPage, "returnByValue": true}, b.session)
				if err != nil {
					return id, clip{}, err
				}
			}
		case m, ok := <-b.events:
			if !ok {
				return id, clip{}, errWindow
			}
			if m.Method == "Target.detachedFromTarget" {
				var t struct{ SessionID string }
				json.Unmarshal(m.Params, &t)
				if t.SessionID == b.session {
					return id, clip{}, errWindow
				}
			}
			if m.SessionID != b.session {
				continue
			}
			switch {
			case m.ID == nav:
				var res struct{ ErrorText string }
				json.Unmarshal(m.Result, &res)
				if m.Error != nil || (res.ErrorText != "" && res.ErrorText != "net::ERR_ABORTED") {
					return id, clip{}, errNetwork
				}
				navigated = true
			case m.Method == "Network.responseReceived":
				var r struct {
					RequestID, Type string
					Response        struct {
						URL    string
						Status int
					}
				}
				if json.Unmarshal(m.Params, &r) != nil || r.Response.Status != 200 {
					continue
				}
				if detailURL(r.Response.URL) {
					pending[r.RequestID] = true
				}
			case m.Method == "Network.loadingFailed":
				var r struct{ RequestID string }
				json.Unmarshal(m.Params, &r)
				delete(pending, r.RequestID)
			case m.Method == "Network.loadingFinished":
				var r struct{ RequestID string }
				json.Unmarshal(m.Params, &r)
				if pending[r.RequestID] {
					delete(pending, r.RequestID)
					n, e := b.send("Network.getResponseBody", dict{"requestId": r.RequestID}, b.session)
					if e != nil {
						return id, clip{}, e
					}
					bodies[n] = true
				}
			case bodies[m.ID]:
				delete(bodies, m.ID)
				var res struct {
					Body          string
					Base64Encoded bool
				}
				if json.Unmarshal(m.Result, &res) != nil {
					continue
				}
				raw := []byte(res.Body)
				if res.Base64Encoded {
					raw, _ = base64.StdEncoding.DecodeString(res.Body)
				}
				if len(raw) > 8<<20 {
					continue
				}
				if id == "" {
					deferred = raw
					continue
				}
				c := parseDetail(raw, id)
				if e := c.restriction(); e != nil {
					return id, c, e
				}
				if len(c.Sources) > 0 {
					return id, c, nil
				}
				marked = marked || c.Marked
			case probe != 0 && m.ID == probe:
				probe = 0
				var result struct{ Result struct{ Value pageInfo } }
				if json.Unmarshal(m.Result, &result) != nil {
					continue
				}
				page = result.Result.Value
				u, e := url.Parse(page.Link)
				if e != nil {
					continue
				}
				pid := extractID(u)
				if pid == "" {
					continue
				}
				if id == "" {
					id = pid
				}
				if pid != id {
					continue
				}
				if page.Denied {
					return id, clip{}, errors.New("作品不可见或已下架")
				}
				if page.Gated && !waiting {
					waiting = true
					report("请在抖音窗口内完成登录或验证，完成后将自动继续")
				}
				if deferred != nil {
					c := parseDetail(deferred, id)
					deferred = nil
					if e := c.restriction(); e != nil {
						return id, c, e
					}
					if len(c.Sources) > 0 {
						return id, c, nil
					}
					marked = marked || c.Marked
				}
				if !marked && page.URL != "" && page.URL == lastURL && time.Since(started) > 7*time.Second && !page.Gated && page.Title != "" {
					v, _ := url.Parse(page.URL)
					if v != nil && (strings.HasSuffix(v.Hostname(), ".douyinvod.com") || strings.HasSuffix(v.Hostname(), ".zjcdn.com")) && strings.Contains(v.Path, "/video/") {
						c := clip{Title: tidy(page.Title, 100)}
						c.add(candidate{URL: page.URL, Width: page.Width, Height: page.Height})
						if len(c.Sources) > 0 {
							return id, c, nil
						}
					}
				}
				lastURL = page.URL
			}
		}
	}
}
func (b *engine) blank() {
	if b != nil {
		msg := `<!doctype html><meta charset=utf-8><title>拾光</title><style>body{display:grid;place-content:center;text-align:center;height:97vh;color:#294168;background:#f3f6fb;font:16px "Microsoft YaHei UI",sans-serif}h2{color:#285ff0}</style><h2>正在保存当前作品</h2><div>请保留此窗口，下一条作品将自动打开。可返回拾光查看进度。</div>`
		b.send("Page.navigate", dict{"url": "data:text/html;charset=utf-8;base64," + base64.StdEncoding.EncodeToString([]byte(msg))}, b.session)
	}
}
