import { build, transform } from "esbuild";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../", import.meta.url));
const dist = new URL("../dist/", import.meta.url);
await mkdir(dist, { recursive: true });
await build({
  absWorkingDir: root,
  entryPoints: ["src/app.js"],
  bundle: true,
  minify: true,
  format: "esm",
  platform: "browser",
  target: "es2022",
  legalComments: "none",
  outfile: "dist/app.js",
});
const css = await readFile(new URL("../src/styles.css", import.meta.url), "utf8");
const result = await transform(css, { loader: "css", minify: true, target: "es2022" });
await writeFile(new URL("styles.css", dist), result.code, "utf8");
console.log("Built dist/app.js and dist/styles.css");
