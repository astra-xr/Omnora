package main

import (
	"bytes"
	"image"
	"image/png"
	"testing"
)

func TestOCRBudget(t *testing.T) {
	for _, width := range []int{128, 16385} {
		var data bytes.Buffer
		if err := png.Encode(&data, image.NewGray(image.Rect(0, 0, width, 1))); err != nil {
			t.Fatal(err)
		}
		if _, err := decodeOCRPNG(&data); (err == nil) != (width == 128) {
			t.Fatal(width, err)
		}
	}
	if _, err := decodeOCRPNG(bytes.NewBufferString("invalid")); err == nil {
		t.Fatal("accepted malformed data")
	}
}
