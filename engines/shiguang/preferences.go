package main

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
)

type preferences struct{ Dir, Browser string }
type browserChoice struct {
	ID, Name  string
	Available bool
	path      string
}

var choices = []browserChoice{
	{ID: "edge", Name: "Microsoft Edge"},
	{ID: "chrome", Name: "Google Chrome"},
	{ID: "chromium", Name: "Chromium"},
	{ID: "brave", Name: "Brave"},
}

func knownBrowser(id string) bool {
	for _, c := range choices {
		if c.ID == id {
			return true
		}
	}
	return false
}
func browserID(path string) string {
	p := strings.ToLower(filepath.ToSlash(path))
	switch filepath.Base(p) {
	case "msedge.exe", "microsoft-edge":
		return "edge"
	case "chrome.exe", "google-chrome":
		if strings.Contains(p, "/chromium/") {
			return "chromium"
		}
		return "chrome"
	case "chromium":
		return "chromium"
	case "brave.exe", "brave-browser":
		return "brave"
	}
	return ""
}
func optionsFor(paths []string) []browserChoice {
	out := append([]browserChoice(nil), choices...)
	for _, path := range paths {
		for i := range out {
			if !out[i].Available && browserID(path) == out[i].ID {
				out[i].path = path
				out[i].Available = true
			}
		}
	}
	return out
}
func resolveBrowser(pref string, paths []string) browserChoice {
	var first browserChoice
	for _, c := range optionsFor(paths) {
		if !c.Available {
			continue
		}
		if c.ID == pref {
			return c
		}
		if first.ID == "" {
			first = c
		}
	}
	return first
}

// Caller holds q.mu so directory and browser cannot overwrite each other.
func (s *service) persist(pref string) error {
	failed := errors.New("无法写入设置，请检查配置目录权限")
	if s.config == "" || os.MkdirAll(filepath.Dir(s.config), 0700) != nil {
		return failed
	}
	f, e := os.CreateTemp(filepath.Dir(s.config), "settings-*.tmp")
	if e != nil {
		return failed
	}
	defer os.Remove(f.Name())
	e = json.NewEncoder(f).Encode(preferences{s.q.dir, pref})
	if ce := f.Close(); e != nil || ce != nil || os.Rename(f.Name(), s.config) != nil {
		return failed
	}
	return nil
}

type browserReply struct {
	Choices                              []browserChoice
	Preferred, Initial, Effective, Error string
}

func (s *service) browserSettings(change bool, id string, paths []string) browserReply {
	s.q.mu.Lock()
	defer s.q.mu.Unlock()
	r := browserReply{Choices: optionsFor(paths), Initial: s.initial}
	if change {
		if !knownBrowser(id) || resolveBrowser(id, paths).ID != id {
			r.Error = "未检测到所选浏览器，请安装后再试"
		} else if err := s.persist(id); err != nil {
			r.Error = err.Error()
		} else {
			s.preferred = id
			web.preferred.Store(id)
		}
	}
	r.Preferred = s.preferred
	r.Effective = resolveBrowser(s.preferred, paths).ID
	return r
}
