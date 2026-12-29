package douyin

import (
	"fmt"
	"strings"
	"testing"
)

func TestSearchFormats(t *testing.T) {
	raw := `{"data":[{"aweme_info":{"aweme_id":7123456789123456789,"desc":"山","author":{"nickname":"作者"},"video":{"duration":61000,"cover":{"url_list":["https://p3.douyinpic.com/img"]}}}},{"aweme_id":"8123456789123456789","video":{}},{"is_ad":true,"aweme_info":{"aweme_id":"1111111111111111111","video":{}}},{"aweme_info":{"aweme_id":"1111111111111111112","images":[{}],"video":{}}},{"user_info":{}}]}`
	h := parseResults([]byte(raw))
	if len(h) != 2 || h[0].ID != testID || h[0].Author != "作者" || h[0].Seconds != 61 || h[0].Cover == "" {
		t.Fatal(h)
	}
}
func TestSearchUniqueLimit(t *testing.T) {
	duplicate := `{"aweme_id":"7123456789123456789","video":{}},`
	raw := `{"data":[` + strings.Repeat(duplicate, searchLimit) +
		`{"aweme_id":"7123456789123456789","desc":"补充标题","video":{"duration":5000}},` +
		`{"aweme_id":"8123456789123456789","video":{}}]}`
	got := parseResults([]byte(raw))
	if len(got) != 2 || got[0].Title != "补充标题" || got[0].Seconds != 5 || got[1].ID != "8123456789123456789" {
		t.Errorf("expected two distinct videos with merged details, got %d entries", len(got))
	}
}

func TestSearchAdsAtBothLevels(t *testing.T) {
	raw := `{"data":[{"aweme_info":{"is_ad":true,"aweme_id":"7123456789123456789","video":{}}},` +
		`{"isAds":1,"awemeInfo":{"awemeId":"8123456789123456789","video":{}}}]}`
	if got := parseResults([]byte(raw)); len(got) != 0 {
		t.Errorf("advertising cards shown as videos: %v", got)
	}
}

func TestSearchScopes(t *testing.T) {
	if searchEndpoint("https://example.org/aweme/v1/web/search/item/", "山") || searchEndpoint("https://www.douyin.com/aweme/v1/web/search/item/?keyword=x", "山") || !searchEndpoint("https://www.douyin.com/aweme/v1/web/search/item/?keyword=%E5%B1%B1", "山") {
		t.Fatal("source mismatch")
	}
	for _, u := range []string{"http://v.douyinpic.com/p", "https://v.douyinpic.com.evil.invalid/p", "file:///secret", "https://127.0.0.1/"} {
		if coverURL(u) != "" {
			t.Fatal(u)
		}
	}
}
func TestSearchIsolation(t *testing.T) {
	f := &finder{state: results{Seq: 2, Live: true}}
	f.merge(1, []hit{{ID: testID}}, "stale")
	if len(f.snapshot().Items) != 0 {
		t.Fatal("stale results")
	}
	f.merge(2, []hit{{ID: testID}, {ID: testID, Author: "作者"}, {ID: "invalid"}}, "")
	if a := f.snapshot().Items; len(a) != 1 || a[0].Author != "作者" {
		t.Fatal(a)
	}
	f.stop()
	for _, ids := range [][]string{nil, {testID, testID}, {"123456789"}} {
		if _, e := f.selected(2, ids); e == nil {
			t.Fatal(ids)
		}
	}
	if _, e := f.selected(1, []string{testID}); e == nil {
		t.Fatal("stale")
	}
	if a, e := f.selected(2, []string{testID}); e != nil || len(a) != 1 {
		t.Fatal(e)
	}
}
func TestSelectedOnly(t *testing.T) {
	f := finder{state: results{Seq: 3, Live: true, Items: []hit{{ID: "123456789"}, {ID: "223456789"}, {ID: "323456789"}}}}
	items, e := f.selected(3, []string{"123456789", "323456789"})
	if e != nil || len(items) != 2 || items[1].ID != "323456789" {
		t.Fatal(items, e)
	}
	if _, e = f.selected(2, []string{"123456789"}); e == nil {
		t.Fatal("stale")
	}
}
func TestBatchLimit(t *testing.T) {
	f := &finder{state: results{Live: true, Seq: 1}}
	var links []string
	for i := 0; i < 101; i++ {
		id := fmt.Sprint(123456780 + i)
		f.merge(1, []hit{{ID: id}}, "")
		links = append(links, desktop(id))
	}
	if len(f.snapshot().Items) != 100 {
		t.Fatal()
	}

	if _, err := linksFor(strings.Join(links, "\n")); err == nil {
		t.Fatal("limit")
	}
	if v, err := linksFor(strings.Join(links[:100], "\n")); err != nil || len(v) != 100 {
		t.Fatal("100")
	}
}
