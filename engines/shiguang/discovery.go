package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/url"
	"regexp"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

var web portal

type portal struct {
	mu           sync.Mutex
	b            *engine
	tab          string
	user         string
	signed       atomic.Bool
	preferred    atomic.Value
	mode, source string
}
type entry struct{ Bvid, Title, Author, Duration string }
type answer struct {
	Items             []entry
	User, Error, Next string
	Open              bool
}

var uidPattern = regexp.MustCompile(`^(?:(?:https?://)?space\.bilibili\.com/|[Uu][Ii][Dd]\s*[:：]?\s*)?([1-9][0-9]{0,18})(?:[/?#].*)?$`)

func pageAddress(mode, text string) (string, error) {
	text = strings.TrimSpace(text)
	switch mode {
	case "webLater":
		return "https://www.bilibili.com/watchlater/list", nil
	case "webList":
		if !strings.HasPrefix(text, "http") {
			text = "https://" + text
		}
		u, e := url.Parse(text)
		if e != nil || u.User != nil || u.Port() != "" || u.Scheme != "https" && u.Scheme != "http" || !(u.Host == "space.bilibili.com" && regexp.MustCompile(`^/[0-9]+/(favlist|lists|channel|series|collection)(/|$)`).MatchString(u.Path) || u.Host == "www.bilibili.com" && strings.HasPrefix(u.Path, "/list/")) {
			return "", errors.New("请粘贴 B 站空间的收藏夹、合集或系列列表链接")
		}
		u.Scheme = "https"
		u.Fragment = ""
		return u.String(), nil
	case "webSpace":
		m := uidPattern.FindStringSubmatch(text)
		if m == nil {
			return "", errors.New("请输入数字 UID 或 space.bilibili.com 主页链接")
		}
		return "https://space.bilibili.com/" + m[1] + "/upload/video", nil
	case "webSearch":
		if len([]rune(text)) < 1 || len([]rune(text)) > 100 {
			return "", errors.New("搜索词长度应为 1 至 100 个字符")
		}
		return "https://search.bilibili.com/video?keyword=" + url.QueryEscape(text), nil
	}
	return "", errors.New("未知来源")
}
func (p *portal) reset() {
	p.signed.Store(false)
	p.user = ""
	p.mode = ""
	p.source = ""
	p.tab = ""
	p.b.close()
	p.b = nil
}
func (p *portal) shutdown() { p.mu.Lock(); defer p.mu.Unlock(); p.reset() }
func (p *portal) open(ctx context.Context) error {
	if p.b.alive() {
		return nil
	}
	p.reset()
	pref, _ := p.preferred.Load().(string)
	exe := resolveBrowser(pref, browserPaths()).path
	if exe == "" {
		return errors.New("请安装可用浏览器，并在右上角「浏览器」中查看检测结果")
	}
	b, e := startEngine(ctx, exe)
	if e != nil {
		return errors.New("无法打开独立浏览器窗口，请在右上角切换浏览器后重试")
	}
	p.b = b
	return nil
}
func (p *portal) navigate(ctx context.Context, tab, addr string) error {
	var result struct{ ErrorText string }
	if e := p.b.call(ctx, "Page.navigate", dict{"url": addr}, tab, &result); e != nil {
		return e
	}
	if result.ErrorText != "" {
		return fmt.Errorf("官网页面加载失败（%s），请检查网络后重试", result.ErrorText)
	}
	return nil
}
func (p *portal) eval(ctx context.Context, tab, expr string, out any) error {
	var r struct {
		Result           struct{ Value json.RawMessage }
		ExceptionDetails json.RawMessage
	}
	if e := p.b.call(ctx, "Runtime.evaluate", dict{"expression": expr, "returnByValue": true, "awaitPromise": true}, tab, &r); e != nil {
		return e
	}
	if len(r.ExceptionDetails) > 0 || len(r.Result.Value) == 0 || json.Unmarshal(r.Result.Value, out) != nil {
		return errors.New("页面尚未就绪，请在官网确认加载后重试")
	}
	return nil
}
func (p *portal) newTab(ctx context.Context) (string, error) {
	var target struct{ TargetID string }
	var s struct{ SessionID string }
	if e := p.b.call(ctx, "Target.createTarget", dict{"url": "about:blank"}, "", &target); e != nil {
		return "", e
	}
	if e := p.b.call(ctx, "Target.attachToTarget", dict{"targetId": target.TargetID, "flatten": true}, "", &s); e != nil {
		return "", e
	}
	return s.SessionID, nil
}
func (p *portal) action(parent context.Context, op, text string) (a answer) {
	if !p.mu.TryLock() {
		return answer{Error: "官网窗口正在处理请求，请稍后再试"}
	}
	defer p.mu.Unlock()
	ctx, cancel := context.WithTimeout(parent, 35*time.Second)
	defer cancel()
	if p.b != nil && !p.b.alive() {
		p.reset()
	}
	defer func() { a.User = p.user; a.Open = p.b.alive() }()
	fail := func(e error) answer {
		if ctx.Err() != nil {
			return answer{Error: "官网响应超时，请检查浏览器窗口"}
		}
		return answer{Error: e.Error()}
	}
	switch op {
	case "webState":
		return
	case "webEnd":
		p.reset()
		return
	case "webLogin":
		if e := p.open(ctx); e != nil {
			return fail(e)
		}
		if e := p.navigate(ctx, p.b.session, "https://passport.bilibili.com/login?gourl=https%3A%2F%2Fwww.bilibili.com%2F"); e != nil {
			return fail(e)
		}
		p.b.call(ctx, "Page.bringToFront", nil, p.b.session, nil)
		return
	case "webVerify":
		if !p.b.alive() {
			return answer{Error: "请先打开登录窗口"}
		}
		var status struct {
			OK   bool
			Name string
		}
		e := p.eval(ctx, p.b.session, `(async()=>{if(location.origin!=='https://www.bilibili.com')return {OK:false};const r=await fetch('https://api.bilibili.com/x/web-interface/nav',{credentials:'include'});const j=await r.json();return {OK:!!j.data?.isLogin,Name:j.data?.uname||''}})()`, &status)
		if e != nil {
			return fail(e)
		}
		if !status.OK {
			p.user = ""
			p.signed.Store(false)
			return answer{Error: "尚未确认登录，请在原登录标签页完成扫码并进入 www.bilibili.com 首页后再试"}
		}
		p.user = status.Name
		if p.user == "" {
			p.user = "已登录"
		}
		p.signed.Store(true)
		return
	case "webSearch", "webSpace", "webList", "webLater":
		if op == "webLater" && !p.signed.Load() {
			return answer{Error: "请先在账号窗口确认 B 站登录"}
		}
		addr, e := pageAddress(op, text)
		if e != nil {
			return fail(e)
		}
		if e = p.open(ctx); e != nil {
			return fail(e)
		}
		if p.tab == "" {
			p.tab, e = p.newTab(ctx)
			if e != nil {
				return fail(e)
			}
		}
		p.source = addr
		if e = p.navigate(ctx, p.tab, addr); e != nil {
			if errors.Is(e, errWindow) {
				p.tab = ""
			}
			return fail(e)
		}
		p.mode = op
		p.b.call(ctx, "Page.bringToFront", nil, p.tab, nil)
	default:
		if p.tab == "" || !p.b.alive() {
			return answer{Error: "请先打开搜索结果或 UP 主投稿页"}
		}
	}
	var prev string
	if op == "webNext" {
		if e := p.eval(ctx, p.tab, p.expression(true), &prev); e != nil {
			return fail(e)
		}
		if prev == "" {
			return answer{Error: "未找到下一页，请在官网手动翻页后点「读取当前页」"}
		}
	}
	deadline := time.Now().Add(12 * time.Second)
	var last string
	for time.Now().Before(deadline) {
		select {
		case <-ctx.Done():
			return fail(ctx.Err())
		case <-time.After(450 * time.Millisecond):
		}
		var page struct {
			Items []entry
			Key   string
		}
		if p.eval(ctx, p.tab, p.expression(false), &page) != nil || page.Key == "" || page.Key == prev {
			continue
		}
		if page.Key != last {
			last = page.Key
			continue
		}
		for _, item := range page.Items {
			if validBV.MatchString(item.Bvid) {
				a.Items = append(a.Items, item)
			}
		}
		if len(a.Items) > 0 {
			return
		}
	}
	return answer{Error: "未读取到新视频。请在官网确认是否有结果，完成验证或手动翻页后点「读取当前页」"}
}
func (p *portal) expression(next bool) string {
	address, _ := json.Marshal(p.source)
	return fmt.Sprintf(`(()=>{
 const expected=new URL(%s),goNext=%t;
 if(location.origin!==expected.origin)return null;
 const space=expected.hostname==='space.bilibili.com';
 if(space&&(location.pathname.split('/')[1]!==expected.pathname.split('/')[1]||(expected.pathname.includes('/upload/video')&&!location.pathname.includes('/upload/video'))))return null;
 if(expected.hostname==='www.bilibili.com'&&!(expected.pathname.includes('watchlater')?location.pathname.includes('watchlater'):location.pathname.startsWith(expected.pathname.replace(/\/$/,''))))return null;
 if(expected.hostname==='search.bilibili.com'&&new URL(location.href).searchParams.get('keyword')!==expected.searchParams.get('keyword'))return null;
 const items=new Map();
 const root=space&&expected.pathname.includes('/upload/video')?(document.querySelector('.upload-video-container,.upload-video,.video-list,.space-upload')||document):document;
 for(const a of root.querySelectorAll('a[href*="BV"], [data-bvid]')){
  if(!a.getClientRects().length)continue;
  const u=new URL(a.href||("https://www.bilibili.com/video/"+a.dataset.bvid),location.href);if(u.hostname!=='www.bilibili.com'&&u.hostname!=='bilibili.com')continue;
  const id=u.href.match(/(?:\/|bvid=)(BV[a-zA-Z0-9]{10})(?:[\/?&#]|$)/)?.[1];if(!id)continue;
  const card=a.closest('.bili-video-card,.bili-video-card__wrap,.small-item,.video-card,.bili-video-card__info,.video-item,li')||a.parentElement;
  const val=q=>card?.querySelector(q)?.textContent?.trim()||'';
  const title=val('h3,.bili-video-card__info--tit,.title,.video-name')||a.title||a.querySelector('img')?.alt||a.textContent.trim();
  if(!items.has(id)||!items.get(id).Title)items.set(id,{Bvid:id,Title:title.slice(0,180),Author:(val('.bili-video-card__info--author,.up-name,.bili-video-card__info--owner')||(space?document.querySelector('.nickname,.h-name')?.textContent:'' )||'').slice(0,50),Duration:val('.bili-video-card__stats__duration,.duration,.length').slice(0,16)});
  if(items.size>=100)break;
 }
 const Key=[...items.keys()].join(',');
 if(goNext){
 const btn=[...document.querySelectorAll('button,.be-pager-next,.vui_pagenation--btn-side')].find(n=>n.getClientRects().length&&!n.disabled&&!n.className.includes('disabled')&&n.textContent.trim()==='下一页');
 if(!btn||!Key)return '';btn.click();return Key;
 }
 return {Key,Items:[...items.values()]};
})()`, address, next)
}

// Only the official page sends its own session credentials. No cookie values leave the browser.
func (p *portal) play(ctx context.Context, path string, x *playback) error {
	if !p.signed.Load() {
		return query(ctx, path, x)
	}
	p.mu.Lock()
	defer p.mu.Unlock()
	if !p.signed.Load() {
		return errors.New("会话已更改，请重试")
	}
	if !p.b.alive() {
		p.reset()
		return errors.New("登录窗口已关闭，请重新登录或以访客模式重试")
	}
	addr, _ := json.Marshal(apiBase + path)
	var result struct {
		OK   bool
		Data playback
	}
	e := p.eval(ctx, p.b.session, `(async()=>{
 if(location.origin!=='https://www.bilibili.com')return {OK:false};
 const nav=await (await fetch('https://api.bilibili.com/x/web-interface/nav',{credentials:'include'})).json();
 if(!nav.data?.isLogin)return {OK:false};
 const j=await (await fetch(`+string(addr)+`,{credentials:'include'})).json();
 if(j.code!==0||!j.data)return {OK:true};
 return {OK:true,Data:{dash:j.data.dash,durl:j.data.durl,format:j.data.format}};
 })()`, &result)
	if e != nil {
		return e
	}
	if !result.OK {
		p.user = ""
		p.signed.Store(false)
		return errors.New("登录已失效或首页已关闭，请重新登录")
	}
	*x = result.Data
	return nil
}
