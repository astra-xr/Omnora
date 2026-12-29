package host

import (
	"os"
	"strconv"
	"syscall"
	"unsafe"
)

var createMutex = syscall.NewLazyDLL("kernel32.dll").NewProc("CreateMutexW")

func mutex(s string) (syscall.Handle, error) {
	p, err := syscall.UTF16PtrFromString("Local\\Omnora.Workspace." + s)
	if err != nil {
		return 0, err
	}
	h, _, e := createMutex.Call(0, 0, uintptr(unsafe.Pointer(p)))
	return syscall.Handle(h), e
}

func acquire(name string) (func(), int) {
	h, err := mutex(name)
	if h == 0 {
		return nil, 15
	}
	if err == syscall.ERROR_ALREADY_EXISTS {
		syscall.CloseHandle(h)
		return nil, 10
	}
	return func() { syscall.CloseHandle(h) }, 0
}

// A process-scoped marker, held by Windows until this service exits.
// The host never receives any of the browser's session credentials.
func signalReady() { mutex("Ready." + strconv.Itoa(os.Getpid())) }
