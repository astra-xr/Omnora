package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"regexp"
	"strconv"
	"strings"
	"time"
)

type input struct{ URL, ID string }

var matcher = regexp.MustCompile(`(?i)(?:https?://)?b23\.tv/[a-z\d_-]+|(?:bv[a-z\d]{10}|av\d{1,18})\b(?:/?\?[a-z\d_=&%.+-]*)?`)

func extractInputs(text string) []input {
	var out []input
	seen := map[string]bool{}
	for _, pos := range matcher.FindAllStringIndex(text, -1) {
		if pos[0] > 0 && strings.ContainsAny(text[pos[0]-1:pos[0]], "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_") {
			continue
		}
		m := text[pos[0]:pos[1]]
		var v input
		if i := strings.Index(strings.ToLower(m), "b23.tv/"); i >= 0 {
			v.URL = "https://b23.tv/" + m[i+7:]
		} else {
			raw, q, _ := strings.Cut(m, "?")
			raw = strings.TrimSuffix(raw, "/")
			vals, _ := url.ParseQuery(q)
			if strings.EqualFold(raw[:2], "bv") {
				raw = "BV" + raw[2:]
			} else {
				raw = "av" + raw[2:]
			}
			p := 1
			if vals.Has("p") {
				p, _ = strconv.Atoi(vals.Get("p"))
				if p < 1 || p > 100000 {
					p = 0
				}
			}
			v.ID = fmt.Sprintf("%s?p=%d", raw, p)
			v.URL = v.ID
		}
		if !seen[v.URL] {
			seen[v.URL] = true
			out = append(out, v)
		}
	}
	return out
}

const apiBase = "https://api.bilibili.com"

var client = &http.Client{CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}

func get(ctx context.Context, u string) (*http.Response, error) {
	r, e := http.NewRequestWithContext(ctx, "GET", u, nil)
	if e != nil {
		return nil, errors.New("地址无效")
	}
	r.Header.Set("User-Agent", "BiliGlow/2.0.8")
	if !strings.HasPrefix(u, apiBase) {
		r.Header.Set("Referer", "https://www.bilibili.com/")
	}
	resp, e := client.Do(r)
	if e != nil {
		return nil, errors.New("连接 B 站超时或中断，请检查网络后重试")
	}
	return resp, nil
}
func query(ctx context.Context, path string, d any) error {
	res, e := get(ctx, apiBase+path)
	if e != nil {
		return e
	}
	defer res.Body.Close()
	if res.StatusCode != 200 {
		return fmt.Errorf("B 站接口返回 HTTP %d，请稍后重试", res.StatusCode)
	}
	var obj struct {
		Code    int
		Message string
		Data    json.RawMessage
	}
	if json.NewDecoder(io.LimitReader(res.Body, 8<<20)).Decode(&obj) != nil {
		return errors.New("无法读取 B 站响应，请检查网络或稍后重试")
	}
	if obj.Code != 0 {
		return fmt.Errorf("B 站返回 %d · %s，请确认访客能正常播放", obj.Code, obj.Message)
	}
	if len(obj.Data) == 0 || json.Unmarshal(obj.Data, d) != nil {
		return errors.New("视频信息缺失，请更新工具或重试")
	}
	return nil
}

type part struct {
	Cid      int64
	Part     string
	Duration int
}
type video struct {
	Pic, Desc, Platform string
	Pubdate             int64
	Stat                struct{ View, Like int64 }
	Estimate            int64
	Options             []string
	Season              *season `json:"ugc_season"`
	Bvid, Title         string
	Owner               struct{ Name string }
	Pages               []part
	Rights              struct {
		Pay, IsCooperation int
		UGCpay             int `json:"ugc_pay"`
		DRM                int `json:"is_drm_ugc"`
	}
}

func lookup(ctx context.Context, link string) (video, int, error) {
	ctx, cancel := context.WithTimeout(ctx, 20*time.Second)
	defer cancel()
	var v video
	if strings.HasPrefix(link, "https://b23.tv/") {
		res, e := get(ctx, link)
		if e != nil {
			return v, 0, e
		}
		res.Body.Close()
		u, e := res.Location()
		if e != nil || !(u.Hostname() == "bilibili.com" || strings.HasSuffix(u.Hostname(), ".bilibili.com")) || !strings.HasPrefix(u.Path, "/video/") {
			return v, 0, errors.New("短链未指向普通视频，请粘贴完整视频地址")
		}
		a := extractInputs(u.RequestURI())
		if len(a) != 1 || a[0].ID == "" {
			return v, 0, errors.New("短链解析失败，请粘贴 BV 号")
		}
		link = a[0].ID
	}
	id, pg, _ := strings.Cut(link, "?p=")
	p, _ := strconv.Atoi(pg)
	if p < 1 {
		return v, 0, errors.New("分 P 参数无效，请填写正整数")
	}
	param := "bvid=" + id
	if strings.HasPrefix(id, "av") {
		param = "aid=" + id[2:]
	}
	if e := query(ctx, "/x/web-interface/view?"+param, &v); e != nil {
		return v, 0, e
	}
	if !validBV.MatchString(v.Bvid) || len(v.Pages) == 0 {
		return v, 0, errors.New("视频不存在或无可用分 P")
	}
	if v.Rights.Pay+v.Rights.UGCpay+v.Rights.DRM != 0 {
		return v, 0, errors.New("不支持付费或加密视频")
	}
	if p > len(v.Pages) {
		return v, 0, fmt.Errorf("分 P 超出范围，该视频仅有 %d P", len(v.Pages))
	}
	return v, p, nil
}

var validBV = regexp.MustCompile(`^BV[a-zA-Z0-9]{10}$`)

type preview struct {
	Video video
	P     int
	Error string
}

func inspect(ctx context.Context, s string) preview {
	a := extractInputs(s)
	if len(a) != 1 {
		return preview{Error: "无法解析这条视频链接"}
	}
	v, p, e := lookup(ctx, a[0].URL)
	if e != nil {
		return preview{Error: e.Error()}
	}
	return preview{Video: v, P: p}
}
