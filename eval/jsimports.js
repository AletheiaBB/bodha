// Prints the imports of each JS/TS file named on stdin, using the
// TypeScript compiler's own pre-processor. The evaluation uses it as
// ground truth. Needs the `typescript` package on NODE_PATH.
//
// Input: one file path per line. Output: JSON {"path": ["spec", ...]}.
const fs = require("fs");
const ts = require("typescript");

const out = {};
for (const path of fs.readFileSync(0, "utf8").split("\n").filter(Boolean)) {
  let text;
  try {
    text = fs.readFileSync(path, "utf8");
  } catch {
    continue;
  }
  const info = ts.preProcessFile(text, true, true);
  out[path] = info.importedFiles.map((f) => f.fileName);
}
process.stdout.write(JSON.stringify(out));
