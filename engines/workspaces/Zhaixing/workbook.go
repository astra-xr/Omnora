package main

import (
	"archive/zip"
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"encoding/xml"
	"fmt"
	"io"
	"net/http"
	"strconv"
	"strings"
	"unicode/utf16"
)

type sheet struct {
	name string
	rows [][]string
}

func excelColumn(n int) string {
	s := ""
	for n > 0 {
		n--
		s = string(rune('A'+n%26)) + s
		n /= 26
	}
	return s
}

func (s sheet) write(ctx context.Context, w io.Writer) error {
	b := bufio.NewWriter(w)
	width := len(s.rows[0])
	end := fmt.Sprintf("%s%d", excelColumn(width), len(s.rows))
	fmt.Fprintf(b, `<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><dimension ref="A1:%s"/><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>`, end)
	names := make([]string, width)
	for i, h := range s.rows[0] {
		names[i] = excelColumn(i + 1)
		size := 26
		if strings.Contains(h, "地址") || h == "来源" || h == "处理结果" {
			size = 48
		}
		if strings.HasSuffix(h, "数") || h == "原始行号" {
			size = 14
		}
		fmt.Fprintf(b, `<col min="%d" max="%d" width="%d" customWidth="1"/>`, i+1, i+1, size)
	}
	b.WriteString("</cols><sheetData>")
	for i, row := range s.rows {
		if err := ctx.Err(); err != nil {
			return err
		}
		if len(row) != width {
			return fmt.Errorf("%s第 %d 行列数与表头不一致", s.name, i+1)
		}
		style := 0
		if i == 0 {
			style = 1
		}
		fmt.Fprintf(b, `<row r="%d">`, i+1)
		for j, v := range row {
			if v == "" {
				continue
			}
			if len(v) > 32767 {
				units := 0
				for _, r := range v {
					units += utf16.RuneLen(r)
				}
				if units > 32767 {
					return fmt.Errorf("%s %s%d 超过 Excel 单元格长度限制，请改用 CSV 导出", s.name, names[j], i+1)
				}
			}
			count := (s.name == "任务概览" && (j == 3 || j == 4)) || (s.name == "去重资源" && j == 3) || (s.name == "合并数据" && j == 2)
			if i > 0 && count {
				n, err := strconv.ParseUint(v, 10, 32)
				if err != nil {
					return fmt.Errorf("%s %s%d 计数值无效", s.name, names[j], i+1)
				}
				fmt.Fprintf(b, `<c r="%s%d" t="n"><v>%d</v></c>`, names[j], i+1, n)
				continue
			}
			// Keep scraped values, including leading zeroes and formula prefixes, literal.
			fmt.Fprintf(b, `<c r="%s%d" t="inlineStr" s="%d"><is><t xml:space="preserve">`, names[j], i+1, style)
			if err := xml.EscapeText(b, []byte(v)); err != nil {
				return err
			}
			b.WriteString("</t></is></c>")
		}
		b.WriteString("</row>")
	}
	fmt.Fprintf(b, `</sheetData><autoFilter ref="A1:%s"/></worksheet>`, end)
	return b.Flush()
}

const styleXML = `<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<fonts count="2"><font><sz val="11"/><name val="Microsoft YaHei"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Microsoft YaHei"/></font></fonts>
<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF365699"/><bgColor indexed="64"/></patternFill></fill></fills>
<borders count="1"><border/></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/></cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>`

func buildBook(ctx context.Context, out io.Writer, sheets []sheet) error {
	const rel = `http://schemas.openxmlformats.org/officeDocument/2006/relationships`
	const start = `<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">`
	const media = `application/vnd.openxmlformats-officedocument.spreadsheetml.`
	types := `<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="` + media + `sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="` + media + `styles+xml"/>`
	book := `<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="` + rel + `"><sheets>`
	links := start + `<Relationship Id="style" Type="` + rel + `/styles" Target="styles.xml"/>`
	zipw := zip.NewWriter(out)
	cells := 0
	for i, s := range sheets {
		if len(s.rows) == 0 || len(s.rows[0]) == 0 || len(s.rows) > 1048576 || len(s.rows[0]) > 16384 {
			return fmt.Errorf("%s 缺少表头或超出 Excel 行列限制", s.name)
		}
		cells += len(s.rows) * len(s.rows[0])
		if cells > 2000000 {
			return fmt.Errorf("合计超过 200 万个单元格，请分批导出")
		}
		path := fmt.Sprintf("worksheets/sheet%d.xml", i+1)
		types += `<Override PartName="/xl/` + path + `" ContentType="` + media + `worksheet+xml"/>`
		book += fmt.Sprintf(`<sheet name="%s" sheetId="%d" r:id="s%d"/>`, s.name, i+1, i+1)
		links += fmt.Sprintf(`<Relationship Id="s%d" Type="%s/worksheet" Target="%s"/>`, i+1, rel, path)
		w, err := zipw.Create("xl/" + path)
		if err != nil {
			return err
		}
		if err = s.write(ctx, w); err != nil {
			return err
		}
	}
	for _, file := range [][2]string{
		{"[Content_Types].xml", types + "</Types>"},
		{"_rels/.rels", start + `<Relationship Id="book" Type="` + rel + `/officeDocument" Target="xl/workbook.xml"/></Relationships>`},
		{"xl/workbook.xml", book + "</sheets></workbook>"},
		{"xl/_rels/workbook.xml.rels", links + "</Relationships>"},
		{"xl/styles.xml", styleXML},
	} {
		w, err := zipw.Create(file[0])
		if err != nil {
			return err
		}
		if _, err = io.WriteString(w, file[1]); err != nil {
			return err
		}
	}
	return zipw.Close()
}

func workbook(w http.ResponseWriter, r *http.Request) {
	var req struct {
		Summary, Data, Resources [][]string
		Filtered                 bool
	}
	d := json.NewDecoder(http.MaxBytesReader(w, r.Body, 48<<20))
	if d.Decode(&req) != nil || d.Decode(new(any)) != io.EOF {
		fail(w, "数据无效或超过 48 MiB，请分批导出")
		return
	}
	var buf bytes.Buffer
	sheets := []sheet{{"任务概览", req.Summary}, {"合并数据", req.Data}}
	if !req.Filtered {
		sheets = append(sheets, sheet{"去重资源", req.Resources})
	}
	err := buildBook(r.Context(), &buf, sheets)
	if err != nil {
		fail(w, err.Error())
		return
	}
	w.Header().Set("Content-Type", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
	buf.WriteTo(w)
}
