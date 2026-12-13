import fs from "node:fs";
import commonjs from "@rollup/plugin-commonjs";
import json from "@rollup/plugin-json";
import { nodeResolve } from "@rollup/plugin-node-resolve";
import replace from "@rollup/plugin-replace";
import typescript from "@rollup/plugin-typescript";
import externalGlobals from "rollup-plugin-external-globals";
import importAssets from "rollup-plugin-import-assets";

const manifest = JSON.parse(fs.readFileSync("plugin.json", "utf8"));

// Locale files are keyed by the Russian source; the bundle needs only the
// values, in the order of the English table (see i18n.ts).
function compactLocales() {
  return {
    name: "compact-locales",
    transform(code, id) {
      if (!/\/src\/locales\/\w+\.json$/.test(id)) return null;
      const source = fs.readFileSync("src/i18n.ts", "utf8");
      const table = source.slice(source.indexOf("export const english"));
      const english = new Function("return " + table.slice(table.indexOf("{"), table.indexOf("\n};") + 2))();
      const locale = JSON.parse(code);
      return { code: `export default ${JSON.stringify(Object.keys(english).map(key => locale[key]))};`, map: null };
    },
  };
}

export default {
  input: "./src/index.tsx",
  plugins: [
    typescript(),
    compactLocales(),
    json({ exclude: "src/locales/**" }),
    commonjs(),
    nodeResolve({ browser: true }),
    externalGlobals({
      react: "SP_REACT",
      "react/jsx-runtime": "SP_JSX",
      "react-dom": "SP_REACTDOM",
      "@decky/ui": "DFL",
      "@decky/manifest": JSON.stringify(manifest),
    }),
    replace({ preventAssignment: false, "process.env.NODE_ENV": JSON.stringify("production") }),
    importAssets({ publicPath: `http://127.0.0.1:1337/plugins/${manifest.name}/` }),
    {
      name: "codex-css-bundle",
      load(id) {
        if (id.endsWith("/src/style.css")) return `export default ${JSON.stringify(fs.readFileSync(id, "utf8"))};`;
        return null;
      },
    },
  ],
  context: "window",
  external: ["react", "react-dom", "@decky/ui"],
  treeshake: {
    pureExternalImports: { pure: ["@decky/ui", "@decky/api"] },
    preset: "smallest",
  },
  output: { dir: "dist", format: "esm", sourcemap: false, exports: "default" },
};
