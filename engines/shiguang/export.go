package main

import (
	"archive/zip"
	"bytes"
	"encoding/csv"
	"encoding/xml"
	"fmt"
	"strings"
)

func csvBytes(rows [][]string) []byte {
	var b bytes.Buffer
	b.WriteString("\ufeff")
	w := csv.NewWriter(&b)
	w.UseCRLF = true
	for _, a := range rows {
		r := append([]string(nil), a...)
		for i, s := range r {
			v := strings.TrimSpace(s)
			if len(v) > 0 && strings.ContainsAny(v[:1], "=+-@") {
				r[i] = "'" + s
			}
		}
		w.Write(r)
	}
	w.Flush()
	return b.Bytes()
}
func xlsx(rows [][]string) []byte {
	var b bytes.Buffer
	z := zip.NewWriter(&b)
	put := func(name, s string) { w, _ := z.Create(name); fmt.Fprint(w, s) }
	put("[Content_Types].xml", `<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>`)
	rel := func(typ, target string) string {
		return `<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/` + typ + `" Target="` + target + `"/></Relationships>`
	}
	put("_rels/.rels", rel("officeDocument", "xl/workbook.xml"))
	put("xl/_rels/workbook.xml.rels", rel("worksheet", "worksheets/sheet1.xml"))
	put("xl/workbook.xml", `<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="拾光" sheetId="1" r:id="rId1"/></sheets></workbook>`)
	w, _ := z.Create("xl/worksheets/sheet1.xml")
	fmt.Fprint(w, `<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" state="frozen"/></sheetView></sheetViews><cols><col min="1" max="1" width="48" customWidth="1"/><col min="2" max="20" width="23" customWidth="1"/></cols><sheetData>`)
	for i, r := range rows {
		fmt.Fprintf(w, `<row r="%d">`, i+1)
		for k, v := range r {
			if k >= 26 {
				break
			}
			fmt.Fprintf(w, `<c r="%c%d" t="inlineStr"><is><t>`, 'A'+k, i+1)
			xml.EscapeText(w, []byte(v))
			fmt.Fprint(w, "</t></is></c>")
		}
		fmt.Fprint(w, "</row>")
	}
	fmt.Fprint(w, "</sheetData></worksheet>")
	z.Close()
	return b.Bytes()
}
