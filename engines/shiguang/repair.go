package main

import (
	"os"
	"path/filepath"
	"strings"
)

// Use only paths recorded for this job. The longest suffix wins, so
// .small.mp4 is never confused with the original video.
func suffixes(r recipe) []string {
	var out []string
	if r.Workflow == "handoff" {
		out = append(out, ".omnora.json")
	}
	if r.Workflow == "compress" {
		out = append(out, ".small.mp4")
	}
	for _, a := range [][2]string{{".sub.", r.Sub}, {".danmu.", r.Dan}, {".cover.", r.Cover}, {".", r.Video}, {".", r.Audio}, {".", r.Desc}, {".", r.Meta}} {
		if a[1] != "" {
			out = append(out, a[0]+a[1])
		}
	}
	return out
}

type retained struct {
	paths            []string
	stem, dir, video string
	bytes            int64
}

func remaining(j *job) (recipe, retained) { return remainingExcept(j, nil) }
func remainingExcept(j *job, ignored map[string]bool) (recipe, retained) {
	r := j.Recipe
	var old retained
	if !j.Repair {
		return r, old
	}
	if j.HistoryRef != "" && filepath.IsLocal(j.File) {
		path := filepath.Join(j.Dir, j.File)
		if stem := repairStem(record{File: path, Recipe: j.Recipe}); stem != "" {
			old.stem = stem
			old.dir = filepath.Dir(path)
		}
	}
nextFile:
	for _, f := range j.Files {
		if ignored[f] {
			continue
		}
		rel, e := filepath.Rel(j.Dir, f)
		if e != nil || !filepath.IsLocal(rel) {
			continue
		}
		st, e := os.Lstat(f)
		if e != nil || !st.Mode().IsRegular() || st.Size() == 0 {
			continue
		}
		for _, ext := range suffixes(j.Recipe) {
			if !strings.HasSuffix(f, ext) {
				continue
			}
			switch ext {
			case ".small.mp4":
				r.Workflow = ""
			case ".omnora.json":
				// A handoff manifest is never the metadata JSON.
				continue nextFile
			case ".sub." + r.Sub:
				r.Sub = ""
			case ".danmu." + r.Dan:
				r.Dan = ""
			case ".cover." + r.Cover:
				r.Cover = ""
			case "." + r.Video:
				r.Video = ""
				old.video = f
			case "." + r.Audio:
				r.Audio = ""
			case "." + r.Desc:
				r.Desc = ""
			case "." + r.Meta:
				r.Meta = ""
			default:
				continue
			}
			if old.dir == "" {
				old.dir = filepath.Dir(f)
				old.stem = strings.TrimSuffix(filepath.Base(f), ext)
			}
			old.paths = append(old.paths, f)
			old.bytes += st.Size()
			break
		}
	}
	return r, old
}
func (p retained) needMedia(r recipe) bool {
	return r.Video != "" || p.video == "" && (r.Audio != "" || r.Workflow == "compress")
}
func (q *queue) remember(j *job, path string, when string) {
	rec := record{Ref: token(), Hashes: j.Hashes, Sizes: j.outputSizes, Link: j.Link, ID: j.ID, Title: j.Title, Author: j.Author, File: path, Quality: j.Quality, When: when, Note: j.Warning, Bytes: j.Received, Recipe: j.Recipe, Compat: j.Compat, Files: j.Files}
	if j.Repair {
		for i := len(q.history) - 1; i >= 0; i-- {
			h := q.history[i]
			same := h.ID == j.ID && h.Recipe == j.Recipe && h.Compat == j.Compat && h.File == filepath.Join(j.Dir, j.File)
			if same && (j.HistoryRef != "" && j.HistoryRef == h.Ref || j.HistoryRef == "" && h.Note != "") {
				j.HistoryRef = ""
				q.history[i] = rec
				return
			}
		}
	}
	j.HistoryRef = ""
	q.history = append(q.history, rec)
}
