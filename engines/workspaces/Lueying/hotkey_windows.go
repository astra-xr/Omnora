package main

import (
	"bytes"
	"image"
	"image/png"
	"os/exec"
	"runtime"
	"syscall"
	"unsafe"
)

func hide(c *exec.Cmd) { c.SysProcAttr = &syscall.SysProcAttr{HideWindow: true} }

var user = syscall.NewLazyDLL("user32.dll")
var gdi = syscall.NewLazyDLL("gdi32.dll")

func listenHotkey() {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	user.NewProc("SetProcessDPIAware").Call()
	ok, _, _ := user.NewProc("RegisterHotKey").Call(0, 1, 0x4002|1, 0x53)
	hotkey <- ok != 0
	if ok == 0 {
		return
	}
	var msg struct {
		Wnd     uintptr
		Msg     uint32
		W, L    uintptr
		Time    uint32
		X, Y    int32
		Private uint32
	}
	for {
		n, _, _ := user.NewProc("GetMessageW").Call(uintptr(unsafe.Pointer(&msg)), 0, 0, 0)
		if int32(n) <= 0 {
			return
		}
		if msg.Msg == 0x0312 {
			if b := desktop(); b != nil {
				select {
				case snaps <- b:
				default:
				}
			}
		}
	}
}
func desktop() []byte {
	metric := func(k uintptr) int { v, _, _ := user.NewProc("GetSystemMetrics").Call(k); return int(int32(v)) }
	x, y, w, h := metric(76), metric(77), metric(78), metric(79)
	if w <= 0 || h <= 0 || w*h > 60000000 {
		return nil
	}
	dc, _, _ := user.NewProc("GetDC").Call(0)
	defer user.NewProc("ReleaseDC").Call(0, dc)
	mem, _, _ := gdi.NewProc("CreateCompatibleDC").Call(dc)
	defer gdi.NewProc("DeleteDC").Call(mem)
	bit, _, _ := gdi.NewProc("CreateCompatibleBitmap").Call(dc, uintptr(w), uintptr(h))
	defer gdi.NewProc("DeleteObject").Call(bit)
	old, _, _ := gdi.NewProc("SelectObject").Call(mem, bit)
	ok, _, _ := gdi.NewProc("BitBlt").Call(mem, 0, 0, uintptr(w), uintptr(h), dc, uintptr(x), uintptr(y), 0x40CC0020)
	gdi.NewProc("SelectObject").Call(mem, old)
	if ok == 0 {
		return nil
	}
	buf := image.NewRGBA(image.Rect(0, 0, w, h))
	hdr := [11]int32{40, int32(w), -int32(h), 1 | 32<<16}
	n, _, _ := gdi.NewProc("GetDIBits").Call(mem, bit, 0, uintptr(h), uintptr(unsafe.Pointer(&buf.Pix[0])), uintptr(unsafe.Pointer(&hdr)), 0)
	if int(n) != h {
		return nil
	}
	for i := 0; i < len(buf.Pix); i += 4 {
		buf.Pix[i], buf.Pix[i+2], buf.Pix[i+3] = buf.Pix[i+2], buf.Pix[i], 255
	}
	var b bytes.Buffer
	png.Encode(&b, buf)
	return b.Bytes()
}
