importScripts("lib/sha256.min.js");
self.onmessage = async ({ data }) => {
  const files = Array.isArray(data) ? data : data.files;
  const proof = data.proof ? sha256.create() : null;
  const result = [];
  let bytes = 0;
  for (const [index, file] of files.entries()) {
    try {
      const hash = sha256.create();
      const stride = 4 * 1024 * 1024;
      for (let offset = 0; offset < file.size; offset += stride) {
        const chunk = await file.slice(offset, offset + stride).arrayBuffer();
        hash.update(chunk);
        if (proof) proof.update(sha256.array(chunk));
        bytes += chunk.byteLength;
        postMessage({ index, bytes });
      }
      result.push(hash.hex());
    } catch {
      result.push(null);
    }
  }
  postMessage({ result, manifest: proof?.hex() });
};
