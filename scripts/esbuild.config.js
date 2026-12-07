// Bundles the web pages' JavaScript into data/js/.
// node scripts/esbuild.config.js prod   (minified, what `npm run build` uses)
// node scripts/esbuild.config.js dev    (readable)

const esbuild = require("esbuild");
const fs = require("fs");

// One bundle per entry: source file -> data/js/<name>.js
const bundles = {
  alpine: "src/js-source/alpine-with-collapse.js",
  "app-common": "src/js-source/app-common.js",
  "page-index": "src/js-source/pages/index.js",
  "page-setup": "src/js-source/pages/setup.js",
  "page-settings-overview": "src/js-source/pages/settings-overview.js",
  "page-settings-device": "src/js-source/pages/settings-device.js",
  "page-settings-wifi": "src/js-source/pages/settings-wifi.js",
  "page-settings-mqtt": "src/js-source/pages/settings-mqtt.js",
  "page-settings-memos": "src/js-source/pages/settings-memos.js",
  "page-settings-buttons": "src/js-source/pages/settings-buttons.js",
  "page-settings-leds": "src/js-source/pages/settings-leds.js",
  "page-settings-unbidden-ink": "src/js-source/pages/settings-unbidden-ink.js",
  "page-diagnostics-overview": "src/js-source/pages/diagnostics-overview.js",
  "page-diag-micro": "src/js-source/pages/diag-micro.js",
  "page-diagnostics-routes": "src/js-source/pages/diagnostics-routes.js",
  "page-diag-config": "src/js-source/pages/diag-config.js",
  "page-diagnostics-nvs": "src/js-source/pages/diagnostics-nvs.js",
  "page-404": "src/js-source/pages/404.js",
};

async function buildAll(minify) {
  for (const [name, entry] of Object.entries(bundles)) {
    const outfile = `data/js/${name}.js`;
    await esbuild.build({
      entryPoints: [entry],
      outfile,
      bundle: true,
      minify,
      target: "es2017",
      format: "iife",
      platform: "browser",
      legalComments: "none",
      logLevel: "warning",
    });
    console.log(`${outfile} (${fs.statSync(outfile).size} bytes)`);
  }
}

const mode = process.argv[2];
if (mode !== "dev" && mode !== "prod") {
  console.error("Usage: node scripts/esbuild.config.js dev|prod");
  process.exit(1);
}
buildAll(mode === "prod").catch((error) => {
  console.error(error.message);
  process.exit(1);
});
