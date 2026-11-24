// Ground truth for JavaScript and TypeScript imports, using the
// TypeScript compiler: `preProcessFile` reads the imports and
// `resolveModuleName` turns each into a file, honoring the nearest
// tsconfig.json or jsconfig.json (path aliases, baseUrl), as editors do
// in monorepos. Bodha's own resolver is not used. Needs the `typescript`
// package on NODE_PATH.
//
// When the compiler lands on a type declaration (.d.ts, .d.mts, .d.cts),
// the matching code file next to it is used instead, because a link is
// meant to show the code that runs. Declarations with no code file are
// dropped.
//
// argv[2]: repo root. stdin: one repo-relative file per line.
// stdout: JSON {"file": ["resolved repo-relative file", ...]}.
const fs = require("fs");
const path = require("path");
const ts = require("typescript");

const root = path.resolve(process.argv[2]);
const defaults = { allowJs: true, resolveJsonModule: true, moduleResolution: ts.ModuleResolutionKind.Bundler };
const cache = new Map();

function optionsFor(file) {
  const dir = path.dirname(file);
  if (cache.has(dir)) return cache.get(dir);
  let options = defaults;
  for (const name of ["tsconfig.json", "jsconfig.json"]) {
    const config = ts.findConfigFile(dir, ts.sys.fileExists, name);
    if (config && !path.relative(root, config).startsWith("..")) {
      try {
        const parsed = ts.parseJsonConfigFileContent(ts.readConfigFile(config, ts.sys.readFile).config, ts.sys, path.dirname(config));
        options = { ...parsed.options, allowJs: true, resolveJsonModule: true };
        if (!options.moduleResolution) options.moduleResolution = ts.ModuleResolutionKind.Bundler;
      } catch {
        options = defaults;
      }
      break;
    }
  }
  cache.set(dir, options);
  return options;
}

const DECL = /\.d\.(ts|mts|cts)$/;
const CODE = { ts: [".ts", ".tsx", ".js", ".jsx"], mts: [".mts", ".mjs"], cts: [".cts", ".cjs"] };

function codeFile(resolved) {
  const m = resolved.match(DECL);
  if (!m) return resolved;
  const stem = resolved.slice(0, -m[0].length);
  return CODE[m[1]].map((ext) => stem + ext).find((f) => fs.existsSync(f)) || null;
}

const out = {};
for (const rel of fs.readFileSync(0, "utf8").split("\n").filter(Boolean)) {
  const file = path.join(root, rel);
  let text;
  try {
    text = fs.readFileSync(file, "utf8");
  } catch {
    continue;
  }
  const found = new Set();
  for (const spec of ts.preProcessFile(text, true, true).importedFiles) {
    const hit = ts.resolveModuleName(spec.fileName, file, optionsFor(file), ts.sys).resolvedModule;
    if (!hit || hit.isExternalLibraryImport) continue;
    const real = codeFile(hit.resolvedFileName);
    if (!real) continue;
    const target = path.relative(root, real);
    if (!target.startsWith("..") && !target.includes("node_modules") && target !== rel) {
      found.add(target.split(path.sep).join("/"));
    }
  }
  out[rel] = [...found].sort();
}
process.stdout.write(JSON.stringify(out));
