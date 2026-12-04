import { defineConfig } from "vite";

// Builds one self-contained, minified ES module that Home Assistant loads as a custom panel.
// The output is committed so Marketplace installs need no Node build; CI fails if it is stale.
// Paths are relative to this folder (Vite's root). Not library mode: library mode keeps
// whitespace in ES output, and this bundle is an application entry, not a library.
export default defineConfig({
  build: {
    outDir: "../custom_components/adlar_heatpump/frontend",
    emptyOutDir: false,
    target: "es2022",
    minify: true,
    sourcemap: false,
    copyPublicDir: false,
    modulePreload: false,
    reportCompressedSize: true,
    rolldownOptions: {
      input: "src/main.ts",
      preserveEntrySignatures: false,
      output: {
        format: "es",
        entryFileNames: "adlar-heating-panel.js",
        codeSplitting: false,
      },
    },
  },
});
