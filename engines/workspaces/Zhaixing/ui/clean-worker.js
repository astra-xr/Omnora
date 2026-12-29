// Work on row numbers so that filtering, deduplication and sorting leave the source untouched.
function arrange(
  table,
  {
    column = -1,
    mode = "has",
    query = "",
    key = -2,
    last = false,
    fold = false,
    sort = -1,
    desc = false,
  } = {},
) {
  const norm = (v) => (fold ? v.trim().toLowerCase() : v.trim());
  const q = norm(query);
  function match(row) {
    const cells = column < 0 ? row.slice(3) : [row[column]];
    if (mode === "empty" || mode === "filled") {
      const filled = cells.some((c) => c.trim());
      return mode === "filled" ? filled : !filled;
    }
    if (!q) return true;
    const hit = cells.some((c) =>
      mode === "is" ? norm(c) === q : norm(c).includes(q),
    );
    return mode === "not" ? !hit : hit;
  }
  const seen = new Set(),
    keep = [];
  let matched = 0;
  for (let j = 1; j < table.length; j++) {
    const i = last ? table.length - j : j,
      row = table[i];
    if (!match(row)) continue;
    matched++;
    if (key !== -2) {
      const values = key === -1 ? row.slice(3).map(norm) : [norm(row[key])];
      // Missing keys represent unknown values and must not collapse into one record.
      if (values.some(Boolean)) {
        const id = JSON.stringify(values);
        if (seen.has(id)) continue;
        seen.add(id);
      }
    }
    keep.push(i);
  }
  if (last) keep.reverse();
  if (sort >= 0) {
    const collator = new Intl.Collator("zh-CN", {
      numeric: true,
      sensitivity: fold ? "accent" : "variant",
    });
    keep.sort((a, b) => {
      const x = table[a][sort].trim(),
        y = table[b][sort].trim();
      if (!x || !y) return Number(!x) - Number(!y);
      return collator.compare(x, y) * (desc ? -1 : 1);
    });
  }
  return { matched, indices: Uint32Array.from(keep) };
}
if (typeof module !== "undefined") module.exports = arrange;
else {
  let table;
  self.onmessage = ({ data }) => {
    if (data.table) {
      table = data.table;
      return;
    }
    try {
      const { indices, matched } = arrange(table, data.rules);
      postMessage({ id: data.id, indices, matched }, [indices.buffer]);
    } catch (e) {
      postMessage({ id: data.id, error: e.message });
    }
  };
}
