// Reserve exact name/content pairs before assigning renamed copies.
function reconcile(expected, locals, hashes) {
  const remaining = new Set(expected),
    pending = new Set(locals.keys()),
    matches = [];
  for (const strict of [true, false]) {
    const groups = new Map();
    const key = (hash, size, name) =>
      JSON.stringify([hash, size, strict ? name : null]);
    for (const f of remaining) {
      const id = key(f.Hash, f.Size, f.Name);
      if (!groups.has(id)) groups.set(id, []);
      groups.get(id).push(f);
    }
    for (const i of pending) {
      const f = locals[i],
        id = key(hashes[i], f.size, f.name);
      const found = groups.get(id)?.pop();
      if (found) {
        pending.delete(i);
        remaining.delete(found);
        matches.push([f.name, found.Relative || found.Name]);
      }
    }
  }
  return {
    matches,
    remaining: [...remaining],
    misses: [...pending].map((i) => [locals[i], hashes[i]]),
  };
}
if (typeof module !== "undefined") module.exports = reconcile;
