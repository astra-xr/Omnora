package main

import "testing"

func TestInboxVisibility(t *testing.T) {
	data := []entry{{ID: "private"}}
	files, text := visibleShare(true, "inbox", data, "secret")
	if len(files) != 0 || text != "" {
		t.Fatal("private share leaked")
	}
	files, text = visibleShare(false, "inbox", data, "secret")
	if len(files) != 1 || text != "secret" {
		t.Fatal("lost host files")
	}
	for _, path := range []string{"get", "preview", "remove", "text", "open", "approve", "stop", "extend", "other"} {
		if allowGuest("/api/"+path, "inbox") {
			t.Fatal(path)
		}
	}
	for _, path := range []string{"pair", "list", "unfinished", "new", "chunk", "cancel"} {
		if !allowGuest("/api/"+path, "inbox") {
			t.Fatal(path)
		}
	}
}
func TestReservations(t *testing.T) {
	for _, s := range []string{"-1", "1.2", "1048577", "bad"} {
		if _, _, err := accessMode("inbox", s); err == nil {
			t.Fatal(s)
		}
	}
	if _, _, err := accessMode("fake", ""); err == nil {
		t.Fatal("unknown mode")
	}
	_, n, _ := accessMode("inbox", "1")
	if n != 1<<20 {
		t.Fatal(n)
	}
	reserved := map[string]*part{"a": {entry: entry{From: "设备", Size: 80}}, "b": {entry: entry{From: "电脑", Size: 1000}}}
	stats := inboxStats{Limit: 100, Received: 10}
	if !stats.canAccept(10, reserved) || stats.canAccept(11, reserved) {
		t.Fatal("wrong capacity")
	}
	delete(reserved, "a")
	if !stats.canAccept(90, reserved) || stats.canAccept(91, reserved) {
		t.Fatal("reservation not released")
	}
}
