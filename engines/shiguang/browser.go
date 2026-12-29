package main

import (
	"bufio"
	"context"

	"encoding/json"
	"errors"

	"os"
	"os/exec"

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

var errWindow = errors.New("B 站窗口已关闭或连接失败，请重试")

func startEngine(ctx context.Context, exe string) (*engine, error) {
	dir, e := os.MkdirTemp("", "BiliGlow-web-")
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
	args := []string{"--user-data-dir=" + dir, "--no-first-run", "--no-default-browser-check", "--disable-sync", "--disable-background-mode", "--disable-extensions", "--remote-debugging-pipe", "--window-size=1024,760", "--mute-audio"}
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
		if m.ID == 0 {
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
	return nil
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

type dict map[string]any
