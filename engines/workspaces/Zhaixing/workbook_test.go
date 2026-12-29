package main

import (
	"archive/zip"
	"bytes"
	"context"
	"encoding/xml"
	"io"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestWorkbook(t *testing.T) {
	for n, want := range map[int]string{1: "A", 26: "Z", 27: "AA", 702: "ZZ", 703: "AAA", 16384: "XFD"} {
		if excelColumn(n) != want {
			t.Fatal(n)
		}
	}
	w := httptest.NewRecorder()
	workbook(w, httptest.NewRequest("POST", "/api/workbook", strings.NewReader(`{"Summary":[["概览"]],"Data":[["文本","序号"],["=2+3 <&","0004"]],"Resources":[["资源"]]}`)))
	if w.Code != 200 {
		t.Fatal(w.Body)
	}
	z, err := zip.NewReader(bytes.NewReader(w.Body.Bytes()), int64(w.Body.Len()))
	if err != nil || len(z.File) != 8 {
		t.Fatalf("zip: %v", err)
	}
	for _, f := range z.File {
		src, err := f.Open()
		if err != nil {
			t.Fatal(err)
		}
		b, err := io.ReadAll(src)
		src.Close()
		if err != nil {
			t.Fatal(err)
		}
		if err = xml.Unmarshal(b, new(any)); err != nil {
			t.Fatal(f.Name, err)
		}
		if f.Name == "xl/worksheets/sheet2.xml" && (!bytes.Contains(b, []byte("=2+3 &lt;&amp;")) || bytes.Contains(b, []byte("<f>")) || !bytes.Contains(b, []byte("0004"))) {
			t.Fatal(string(b))
		}
	}
}
func TestWorkbookReject(t *testing.T) {
	for _, rows := range [][][]string{nil, {{}}, {{"a"}, {"a", "b"}}, {{strings.Repeat("测", 32768)}}, {{strings.Repeat("🙂", 16384)}}} {
		if buildBook(context.Background(), io.Discard, []sheet{{"任务", rows}}) == nil {
			t.Fatal("expected validation error")
		}
	}
	c, cancel := context.WithCancel(context.Background())
	cancel()
	if buildBook(c, io.Discard, []sheet{{"任务", [][]string{{"a"}}}}) == nil {
		t.Fatal("cancel")
	}
}

func TestFilteredWorkbook(t *testing.T) {
	w := httptest.NewRecorder()
	workbook(w, httptest.NewRequest("POST", "/api/workbook", strings.NewReader(`{"Filtered":true,"Summary":[["页面","地址","状态","行数"],["甲","abc","已整理","1"]],"Data":[["页面","地址","原始行号","值"],["甲","abc","7","002"]],"Resources":[["不应出现"]]}`)))
	if w.Code != 200 {
		t.Fatal(w.Body)
	}
	z, err := zip.NewReader(bytes.NewReader(w.Body.Bytes()), int64(w.Body.Len()))
	if err != nil || len(z.File) != 7 {
		t.Fatalf("filtered workbook: %v", err)
	}
	for _, f := range z.File {
		if f.Name == "xl/worksheets/sheet3.xml" {
			t.Fatal("unexpected resources")
		}
	}
}
