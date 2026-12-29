package main

import (
	"fmt"
	"strconv"
)

// Receipt totals persist when a host removes a file from the share. In-progress
// files reserve their full declared length until committed or discarded.
type inboxStats struct {
	Limit, Received int64
	Count           int
}

var receipts inboxStats

func accessMode(mode, limit string) (string, int64, error) {
	if mode == "" {
		mode = "both"
	}
	switch mode {
	case "both", "readonly":
		return mode, 0, nil
	case "inbox":
		if limit == "" {
			return mode, 0, nil
		}
		n, err := strconv.ParseInt(limit, 10, 64)
		if err != nil || n < 0 || n > 1048576 {
			return "", 0, fmt.Errorf("接收上限应为 0 到 1048576 的整数 MiB，0 表示不限")
		}
		return mode, n << 20, nil
	}
	return "", 0, fmt.Errorf("未知的分享模式")
}
func (s inboxStats) reserved(transfers map[string]*part) int64 {
	var n int64
	for _, t := range transfers {
		if t.From == "设备" {
			n += t.Size
		}
	}
	return n
}
func (s inboxStats) canAccept(size int64, transfers map[string]*part) bool {
	return s.Limit == 0 || size <= s.Limit-s.Received-s.reserved(transfers)
}
func visibleShare(guest bool, mode string, items []entry, text string) ([]entry, string) {
	if guest && mode == "inbox" {
		return []entry{}, ""
	}
	return append([]entry{}, items...), text
}
