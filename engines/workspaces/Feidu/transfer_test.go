package main

import (
	"crypto/sha256"
	"crypto/tls"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"testing"
)

func TestTransfer(t *testing.T) {
	m := http.NewServeMux()
	initApp(m)
	defer shutdownApp()
	inbox = t.TempDir()
	ips = []string{"127.0.0.1"}
	orig := allowedPeer
	defer func() { allowedPeer = orig }()
	allowedPeer = func(ip net.IP) bool { return ip.IsLoopback() }
	host := func(route string) {
		r := httptest.NewRequest("POST", "http://localhost/api/"+route, nil)
		w := httptest.NewRecorder()
		m.ServeHTTP(w, r)
		if w.Code != 200 {
			t.Fatal(w.Body.String())
		}
	}
	host("share?ip=127.0.0.1")
	mu.Lock()
	raw := info["url"]
	fp := info["fp"]
	mu.Unlock()
	url, key, _ := strings.Cut(raw, "/#")
	dev := secret()
	c := http.Client{Transport: &http.Transport{TLSClientConfig: &tls.Config{InsecureSkipVerify: true, VerifyConnection: func(cs tls.ConnectionState) error {
		if fmt.Sprintf("%X", sha256.Sum256(cs.PeerCertificates[0].Raw)) != fp {
			return fmt.Errorf("wrong test certificate")
		}
		return nil
	}}}}
	call := func(route, body string, want int) string {
		r, _ := http.NewRequest("POST", url+"/api/"+route, strings.NewReader(body))
		r.Header.Set("X-Session", key)
		r.Header.Set("X-Device", dev)
		resp, e := c.Do(r)
		if e != nil {
			t.Fatal(e)
		}
		defer resp.Body.Close()
		data, _ := io.ReadAll(resp.Body)
		if resp.StatusCode != want {
			t.Fatal(route, string(data))
		}
		return strings.TrimSpace(string(data))
	}
	call("list", "", 403)
	pin := strings.Trim(call("pair", "", 200), "\"")
	host("approve?allow=yes&code=" + pin)
	call("list", "", 200)
	var init struct {
		ID     string
		Offset int
	}
	json.Unmarshal([]byte(call("new", `{"name":"../文件.txt","size":6}`, 200)), &init)
	id := init.ID
	call("chunk?id="+id+"&offset=0", "abc", 200)
	call("chunk?id="+id+"&offset=0", "xyz", 400)
	json.Unmarshal([]byte(call("new", `{"resume":"`+id+`","name":"../文件.txt","size":6}`, 200)), &init)
	if init.Offset != 3 || init.ID != id {
		t.Fatal(init)
	}
	call("chunk?id="+id+"&offset=3", "def", 200)
	if call("get?id="+id, "", 200) != "abcdef" {
		t.Fatal("content mismatch")
	}
	list, _ := os.ReadDir(inbox)
	if len(list) != 1 || list[0].Name() != id[:12]+"_文件.txt" {
		t.Fatal(list)
	}
	status := call("new", `{"name":"文件.txt","size":6,"resume":"`+id+`"}`, 200)
	if !strings.Contains(status, `"done":true`) {
		t.Fatal("replayed request not recognized", status)
	}
	var tmp struct{ ID string }
	json.Unmarshal([]byte(call("new", `{"name":"discard.txt","size":8}`, 200)), &tmp)
	call("chunk?id="+tmp.ID+"&offset=0", "abc", 200)
	call("cancel?id="+tmp.ID, "", 200)
	call("chunk?id="+tmp.ID+"&offset=3", "de", 400)
	if _, e := os.Stat(cache + "/" + tmp.ID); !os.IsNotExist(e) {
		t.Fatal("partial not removed")
	}
	dev = secret()
	call("list", "", 403)
	host("stop")
}

func TestBundleNames(t *testing.T) {
	used := map[string]bool{}
	name := zipPath("../学习/习题/文件.txt", "文件.txt")
	if name != "学习/习题/文件.txt" {
		t.Fatal(name)
	}
	if uniquePath(name, used) != name || uniquePath(name, used) != "学习/习题/文件 (2).txt" {
		t.Fatal("collision")
	}
	if strings.Contains(zipPath("..\\..\\C:\\tmp\\x", "x"), "..") {
		t.Fatal("escape")
	}
}
