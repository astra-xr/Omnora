package main

import (
	"bytes"
	"context"
	"errors"
	"github.com/Eyevinn/mp4ff/mp4"
	"io"
	"os"
	"sort"
)

var badTrack = errors.New("不支持的分轨结构或文件不完整")

type fragment struct {
	src      *os.File
	off, end int64
	ts       float64
	head     *mp4.MoofBox
}
type track struct {
	ftyp   *mp4.FtypBox
	moov   *mp4.MoovBox
	chunks []fragment
}

func parseTrack(ctx context.Context, f *os.File, id uint32, kind string) (track, error) {
	var t track
	st, e := f.Stat()
	if e != nil {
		return t, e
	}
	var scale uint32
	for off := int64(0); off < st.Size(); {
		if ctx.Err() != nil {
			return t, ctx.Err()
		}
		k, _, next, ok := boxAt(f, off, st.Size())
		if !ok {
			return t, badTrack
		}
		if k == "ftyp" || k == "moov" || k == "moof" {
			if next-off > 16<<20 {
				return t, badTrack
			}
			b, e := mp4.DecodeBox(uint64(off), io.NewSectionReader(f, off, next-off))
			if e != nil {
				return t, badTrack
			}
			switch h := b.(type) {
			case *mp4.FtypBox:
				t.ftyp = h
			case *mp4.MoovBox:
				if len(h.Traks) != 1 || h.Mvex == nil || h.Mvex.Trex == nil || h.Trak.Mdia.Hdlr.HandlerType != kind || h.IsEncrypted(h.Trak.Tkhd.TrackID) {
					return t, badTrack
				}
				scale = h.Trak.Mdia.Mdhd.Timescale
				h.Trak.Tkhd.TrackID = id
				h.Mvex.Trex.TrackID = id
				t.moov = h
			case *mp4.MoofBox:
				if scale == 0 || len(h.Trafs) != 1 || h.Traf.Tfdt == nil || int64(h.Size()) != next-off {
					return t, badTrack
				}
				h.Traf.Tfhd.TrackID = id
				typ, _, end, ok := boxAt(f, next, st.Size())
				if !ok || typ != "mdat" {
					return t, badTrack
				}
				ts := float64(h.Traf.Tfdt.BaseMediaDecodeTime()) / float64(scale)
				t.chunks = append(t.chunks, fragment{f, next, end, ts, h})
				next = end
			}
		}
		off = next
	}
	if t.ftyp == nil || t.moov == nil || len(t.chunks) == 0 {
		return t, badTrack
	}
	return t, nil
}

// Keep media data on disk. Each moof retains its original size and relative data offsets.
func mux(ctx context.Context, v, a, out string) error {
	vf, e := os.Open(v)
	if e != nil {
		return e
	}
	defer vf.Close()
	af, e := os.Open(a)
	if e != nil {
		return e
	}
	defer af.Close()
	x, e := parseTrack(ctx, vf, 1, "vide")
	if e != nil {
		return e
	}
	y, e := parseTrack(ctx, af, 2, "soun")
	if e != nil {
		return e
	}
	h := x.moov
	h.Mvhd.NextTrackID = 3
	au := y.moov.Trak
	if y.moov.Mvhd.Timescale != h.Mvhd.Timescale && y.moov.Mvhd.Timescale > 0 {
		au.Tkhd.Duration = au.Tkhd.Duration * uint64(h.Mvhd.Timescale) / uint64(y.moov.Mvhd.Timescale)
	}
	h.AddChild(au)
	h.Mvex.AddChild(y.moov.Mvex.Trex)
	f, e := os.Create(out)
	if e != nil {
		return e
	}
	defer f.Close()
	if e = x.ftyp.Encode(f); e != nil {
		return e
	}
	if e = h.Encode(f); e != nil {
		return e
	}
	list := append(x.chunks, y.chunks...)
	sort.SliceStable(list, func(i, j int) bool { return list[i].ts < list[j].ts })
	for i, c := range list {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		c.head.Mfhd.SequenceNumber = uint32(i + 1)
		if tf := c.head.Traf.Tfhd; tf.HasBaseDataOffset() {
			here, err := f.Seek(0, io.SeekCurrent)
			if err != nil {
				return err
			}
			start := c.off - int64(c.head.Size())
			if tf.BaseDataOffset < uint64(start) || tf.BaseDataOffset > uint64(c.end) {
				return badTrack
			}
			tf.BaseDataOffset = uint64(here) + (tf.BaseDataOffset - uint64(start))
		}
		var buf bytes.Buffer
		if e = c.head.Encode(&buf); e != nil || uint64(buf.Len()) != c.head.Size() {
			return badTrack
		}
		if _, e = buf.WriteTo(f); e != nil {
			return e
		}
		if _, e = io.CopyN(f, io.NewSectionReader(c.src, c.off, c.end-c.off), c.end-c.off); e != nil {
			return e
		}
	}
	return f.Sync()
}
