//go:build !windows

package host

func acquire(string) (func(), int) { return func() {}, 0 }
func signalReady()                 {}
