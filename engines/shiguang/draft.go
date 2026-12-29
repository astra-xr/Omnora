package main

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strconv"
	"time"
)

// Only keep canonical input IDs and display fields. Raw pasted text, dynamic
// media URLs, cookies and signed cover URLs do not belong in the draft.
type draftVideo struct {
	Bvid, Title, Platform string
	Owner                 struct{ Name string }
	Stat                  struct{ View, Like int64 }
	Pubdate               int64
	Pages                 []struct {
		Part     string
		Duration int
	}
}
type draft struct {
	Links, Pending, Failed, Chosen, Defaults, More, Manual []string
	Videos                                                 []draftVideo
	Saved                                                  string
}

func (d *draft) valid() bool {
	if len(d.Links) == 0 || len(d.Links) > batchLimit || len(d.Videos) > batchLimit || len(d.More) > 10000 {
		return false
	}
	inputs := make(map[string]bool)
	for _, v := range d.Links {
		if inputs[v] || !validInput(v) {
			return false
		}
		inputs[v] = true
	}
	for _, list := range [][]string{d.Pending, d.Failed} {
		for _, key := range list {
			if !inputs[key] {
				return false
			}
			delete(inputs, key)
		}
	}
	for _, key := range d.More {
		if !validBV.MatchString(key) {
			return false
		}
	}
	if len(d.Videos) > len(inputs) {
		return false
	}
	pages := map[string]bool{}
	seen := map[string]bool{}
	for _, v := range d.Videos {
		if seen[v.Bvid] {
			return false
		}
		seen[v.Bvid] = true
		if len(v.Pages) < 1 || len(v.Pages) > 10000 {
			return false
		}
		if v.Platform == "抖音" {
			if len(v.Pages) != 1 || !dy(v.Bvid) || !validInput(v.Bvid) {
				return false
			}
			pages[v.Bvid] = true
		} else if !validBV.MatchString(v.Bvid) {
			return false
		} else {
			for i := range v.Pages {
				pages[v.Bvid+"?p="+strconv.Itoa(i+1)] = true
			}
		}
	}
	for _, list := range [][]string{d.Chosen, d.Defaults, d.Manual} {
		unique := map[string]bool{}
		for _, key := range list {
			if unique[key] {
				return false
			}
			unique[key] = true
			if !pages[key] {
				return false
			}
		}
	}
	return true
}
func (s *service) draftOp(op string, d draft) dict {
	if s.config == "" {
		return dict{"Error": "配置目录不可用"}
	}
	path := filepath.Join(filepath.Dir(s.config), "collection-v1.json")
	switch op {
	case "saveDraft":
		if !d.valid() {
			return dict{"Error": "草稿内容无效，请分批保存"}
		}
		d.Saved = time.Now().Format("2006-01-02 15:04:05")
		data, e := json.Marshal(d)
		if e != nil || len(data) > 3<<20 {
			return dict{"Error": "草稿超过 3 MB，请分批保存"}
		}
		if atomicFile(path, data) != nil {
			return dict{"Error": "草稿保存失败，请检查目录权限"}
		}
	case "deleteDraft":
		if e := os.Remove(path); e != nil && !errors.Is(e, os.ErrNotExist) {
			return dict{"Error": "无法删除本地草稿"}
		}
		return dict{}
	case "draftInfo", "loadDraft":
		d = draft{}
		data, e := os.ReadFile(path)
		if os.IsNotExist(e) {
			return dict{}
		}
		if e != nil || len(data) > 3<<20 || json.Unmarshal(data, &d) != nil || !d.valid() {
			return dict{"Error": "本地草稿无法读取，可删除后重新保存"}
		}
		if op == "loadDraft" {
			return dict{"Draft": d}
		}
	}
	return dict{"Saved": d.Saved, "Count": len(d.Chosen), "Pending": len(d.Pending)}
}
