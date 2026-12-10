import { readFileSync } from "node:fs";
import { defineConfig, type Plugin } from "vite";

const proxy = { "/api": "http://127.0.0.1:8000" };
const cliSource = new URL("../cli/__main__.py", import.meta.url);
const downloadPath = "/downloads/cedar-cli.py";

function cliDownload(): Plugin {
  return {
    name: "cedar-cli-download",
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        if (req.url?.split("?")[0] !== downloadPath) return next();
        res.setHeader("Content-Type", "application/octet-stream");
        res.setHeader("Content-Disposition", 'attachment; filename="cedar-cli.py"');
        res.setHeader("Cache-Control", "no-cache");
        res.end(readFileSync(cliSource));
      });
    },
    generateBundle() {
      this.emitFile({ type: "asset", fileName: downloadPath.slice(1), source: readFileSync(cliSource) });
    },
  };
}

export default defineConfig({
  plugins: [cliDownload()],
  server: { proxy },
  preview: { proxy },
});
