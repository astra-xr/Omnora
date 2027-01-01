package main

import "errors"

// Linux uses its existing launch path.
func startProbeBrowser(exe, addr string) (func() error, error) {
	return nil, errors.New("Windows probe unavailable")
}
