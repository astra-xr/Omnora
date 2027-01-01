package main

import (
	"errors"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"syscall"
	"time"
	"unsafe"
)

var probeKernel = systemDLL("kernel32.dll")

type probeLimits struct {
	processTime, jobTime int64
	flags                uint32
	minWS, maxWS         uintptr
	activeLimit          uint32
	affinity             uintptr
	priority, scheduling uint32
	io                   [6]uint64
	memory               [4]uintptr
}

type probeAccounting struct {
	times                             [4]int64
	faults, total, active, terminated uint32
}

func startProbeBrowser(exe, addr string) (func() error, error) {
	root := os.Getenv("APPDATA")
	// The desktop verifier supplies a disposable profile root, shared by
	// these three variables. Never attach to a normal browser profile.
	if !probing() || !filepath.IsAbs(root) || root != os.Getenv("LOCALAPPDATA") || root != os.Getenv("USERPROFILE") {
		return nil, errors.New("missing isolated probe profile")
	}
	profile, err := os.MkdirTemp(root, "EdgeProbe-")
	if err != nil {
		return nil, err
	}
	// The desktop verifier owns the temporary directory and removes it
	// after this process exits and the probe job has drained.
	return startProbeJob(exe, "--app="+addr, "--window-size=1040,820", "--no-first-run",
		"--no-default-browser-check", "--user-data-dir="+profile, "--disable-background-mode",
		"--disable-background-networking", "--disable-sync", "--disable-extensions")
}

func startProbeJob(exe string, args ...string) (func() error, error) {
	if !probing() || !filepath.IsAbs(exe) {
		return nil, errors.New("invalid probe invocation")
	}
	job, _, err := probeKernel.NewProc("CreateJobObjectW").Call(0, 0)
	if job == 0 {
		return nil, err
	}
	var limits probeLimits
	limits.flags = 0x2000 // JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
	ok, _, err := probeKernel.NewProc("SetInformationJobObject").Call(job, 9,
		uintptr(unsafe.Pointer(&limits)), unsafe.Sizeof(limits))
	if ok == 0 {
		syscall.CloseHandle(syscall.Handle(job))
		return nil, err
	}
	if err := launchInProbeJob(job, exe, args); err != nil {
		syscall.CloseHandle(syscall.Handle(job))
		return nil, err
	}
	return sync.OnceValue(func() error {
		defer syscall.CloseHandle(syscall.Handle(job))
		// The initial browser can exit before its background helpers.
		// Stop only members of our unnamed, non-inheritable job.
		if ok, _, err := probeKernel.NewProc("TerminateJobObject").Call(job, 0); ok == 0 {
			return err
		}
		query := probeKernel.NewProc("QueryInformationJobObject")
		deadline := time.Now().Add(5 * time.Second)
		for {
			var status probeAccounting
			if ok, _, err := query.Call(job, 1, uintptr(unsafe.Pointer(&status)), unsafe.Sizeof(status), 0); ok == 0 {
				return err
			}
			if status.active == 0 {
				return nil
			}
			if time.Now().After(deadline) {
				return errors.New("probe job did not drain")
			}
			time.Sleep(25 * time.Millisecond)
		}
	}), nil
}

func launchInProbeJob(job uintptr, exe string, args []string) error {
	// PROC_THREAD_ATTRIBUTE_JOB_LIST attaches the job at process creation.
	// A failure (including incompatible nesting) must not launch untracked.
	const jobList = 0x0002000d
	const extendedStartup = 0x00080000
	init := probeKernel.NewProc("InitializeProcThreadAttributeList")
	var size uintptr
	if _, _, err := init.Call(0, 1, 0, uintptr(unsafe.Pointer(&size))); size == 0 {
		return err
	}
	attrs := make([]byte, size)
	ptr := unsafe.Pointer(&attrs[0])
	if ok, _, err := init.Call(uintptr(ptr), 1, 0, uintptr(unsafe.Pointer(&size))); ok == 0 {
		return err
	}
	defer probeKernel.NewProc("DeleteProcThreadAttributeList").Call(uintptr(ptr))
	if ok, _, err := probeKernel.NewProc("UpdateProcThreadAttribute").Call(
		uintptr(ptr), 0, jobList, uintptr(unsafe.Pointer(&job)), unsafe.Sizeof(job), 0, 0); ok == 0 {
		return err
	}
	var startup struct {
		syscall.StartupInfo
		attributes unsafe.Pointer
	}
	startup.Cb = uint32(unsafe.Sizeof(startup))
	startup.attributes = ptr
	path, err := syscall.UTF16PtrFromString(exe)
	if err != nil {
		return err
	}
	argv := []string{syscall.EscapeArg(exe)}
	for _, arg := range args {
		argv = append(argv, syscall.EscapeArg(arg))
	}
	line, err := syscall.UTF16PtrFromString(strings.Join(argv, " "))
	if err != nil {
		return err
	}
	var proc syscall.ProcessInformation
	err = syscall.CreateProcess(path, line, nil, nil, false, extendedStartup, nil, nil, &startup.StartupInfo, &proc)
	runtime.KeepAlive(&job)
	runtime.KeepAlive(attrs)
	if err != nil {
		return err
	}
	syscall.CloseHandle(proc.Thread)
	syscall.CloseHandle(proc.Process)
	return nil
}
