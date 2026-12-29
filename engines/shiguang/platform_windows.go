package main

import (
	"biliglow/douyin"
	"errors"
	"fmt"

	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"syscall"
	"unsafe"
)

func attachPipes(cmd *exec.Cmd, in, out *os.File) error { return douyin.AttachPipes(cmd, in, out) }
func browserPaths() []string                            { return douyin.BrowserPaths() }

func winStr(s string) *uint16 { v, _ := syscall.UTF16PtrFromString(s); return v }
func systemDLL(name string) *syscall.LazyDLL {
	return syscall.NewLazyDLL(filepath.Join(os.Getenv("SystemRoot"), "System32", name))
}
func alert(s string) {
	systemDLL("user32.dll").NewProc("MessageBoxW").Call(0, uintptr(unsafe.Pointer(winStr(s))), uintptr(unsafe.Pointer(winStr("拾光 · 双平台下载器"))), 0x10|0x10000)
}
func explore(path string) error {
	c := exec.Command(filepath.Join(os.Getenv("SystemRoot"), "explorer.exe"), path)
	if err := c.Start(); err != nil {
		return err
	}
	return c.Process.Release()
}

var (
	ole      = systemDLL("ole32.dll")
	coInit   = ole.NewProc("CoInitializeEx")
	coUninit = ole.NewProc("CoUninitialize")
	coCreate = ole.NewProc("CoCreateInstance")
	coFree   = ole.NewProc("CoTaskMemFree")
)

// IFileOpenDialog with FOS_PICKFOLDERS. The shell dialog runs on its own STA thread.
type comObj struct{ Methods *[32]uintptr }

//go:uintptrescapes
func (o *comObj) call(i int, args ...uintptr) uint32 {
	code, _, _ := syscall.SyscallN(o.Methods[i], append([]uintptr{uintptr(unsafe.Pointer(o))}, args...)...)
	runtime.KeepAlive(o)
	return uint32(code)
}
func pickFolder(label string) (string, error) {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	fail := errors.New("无法打开系统文件夹选择器")
	code, _, _ := coInit.Call(0, 2)
	if int32(code) < 0 {
		return "", fail
	}
	defer coUninit.Call()
	cls := syscall.GUID{Data1: 0xdc1c5a9c, Data2: 0xe88a, Data3: 0x4dde, Data4: [8]byte{0xa5, 0xa1, 0x60, 0xf8, 0x2a, 0x20, 0xae, 0xf7}}
	iid := syscall.GUID{Data1: 0xd57c7288, Data2: 0xd4ad, Data3: 0x4768, Data4: [8]byte{0xbe, 0x02, 0x9d, 0x96, 0x95, 0x32, 0xd9, 0x60}}
	var dialog *comObj
	code, _, _ = coCreate.Call(uintptr(unsafe.Pointer(&cls)), 0, 1, uintptr(unsafe.Pointer(&iid)), uintptr(unsafe.Pointer(&dialog)))
	if int32(code) < 0 || dialog == nil {
		return "", fail
	}
	defer dialog.call(2)
	var flags uint32
	dialog.call(10, uintptr(unsafe.Pointer(&flags)))
	if dialog.call(9, uintptr(flags|0x20|0x40|0x800|0x2000000)) != 0 {
		return "", fail
	}
	title := winStr(label)
	dialog.call(17, uintptr(unsafe.Pointer(title)))
	runtime.KeepAlive(title)
	parent, _, _ := systemDLL("user32.dll").NewProc("GetForegroundWindow").Call()
	hr := dialog.call(3, parent)
	if hr == 0x800704c7 {
		return "", nil
	}
	if hr != 0 {
		return "", fail
	}
	var item *comObj
	if dialog.call(20, uintptr(unsafe.Pointer(&item))) != 0 || item == nil {
		return "", fail
	}
	defer item.call(2)
	var name *uint16
	if item.call(5, 0x80058000, uintptr(unsafe.Pointer(&name))) != 0 || name == nil {
		return "", fail
	}
	defer coFree.Call(uintptr(unsafe.Pointer(name)))
	n := 0
	for n < 32767 && *(*uint16)(unsafe.Add(unsafe.Pointer(name), uintptr(n)*2)) != 0 {
		n++
	}
	return syscall.UTF16ToString(unsafe.Slice(name, n)), nil
}

func freeSpace(path string) uint64 {
	var available uint64
	ok, _, _ := systemDLL("kernel32.dll").NewProc("GetDiskFreeSpaceExW").Call(uintptr(unsafe.Pointer(winStr(path))), uintptr(unsafe.Pointer(&available)), 0, 0)
	if ok == 0 {
		return 0
	}
	return available
}
func hide(c *exec.Cmd) { c.SysProcAttr = &syscall.SysProcAttr{HideWindow: true} }
func instance() (func(), error) {
	h, _, e := systemDLL("kernel32.dll").NewProc("CreateMutexW").Call(0, 0, uintptr(unsafe.Pointer(winStr(`Local\ShiguangDesktopV2`))))
	if h == 0 {
		return nil, errors.New("无法锁定下载队列，请重试")
	}
	release := func() { syscall.CloseHandle(syscall.Handle(h)) }
	if e == syscall.ERROR_ALREADY_EXISTS {
		failureCode = 10
		release()
		return nil, errors.New("拾光已启动，请切回原窗口。如刚刚关闭，请稍等几秒后再试")
	}
	return release, nil
}

// One process-lifetime marker after the browser's authenticated status poll.
func signalReady() {
	if !managed() {
		return
	}
	name := fmt.Sprintf("Local\\Omnora.Workspace.Ready.%d", os.Getpid())
	systemDLL("kernel32.dll").NewProc("CreateMutexW").Call(0, 0, uintptr(unsafe.Pointer(winStr(name))))
}
