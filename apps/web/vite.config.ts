import tailwindcss from "@tailwindcss/vite";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig, type Plugin } from "vite";

const proxy = { "/api": { target: "http://127.0.0.1:8000", ws: true } };
const cliDir = fileURLToPath(new URL("../cli", import.meta.url));
const downloadPath = "/downloads/cedar-cli.pyz";

const CRC32_TABLE = (() => {
  const table = new Uint32Array(256);
  for (let i = 0; i < 256; i++) {
    let c = i;
    for (let k = 0; k < 8; k++) {
      c = (c & 1) !== 0 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    }
    table[i] = c >>> 0;
  }
  return table;
})();

function crc32(data: Buffer): number {
  let c = 0xffffffff;
  for (let i = 0; i < data.length; i++) {
    c = CRC32_TABLE[(c ^ data[i]) & 0xff] ^ (c >>> 8);
  }
  return (c ^ 0xffffffff) >>> 0;
}

function collectPythonFiles(dir: string, root: string): Array<{ name: string; content: Buffer }> {
  const entries: Array<{ name: string; content: Buffer }> = [];
  for (const name of readdirSync(dir)) {
    if (name === "__pycache__" || name === "build_bundle.py") continue;
    const full = join(dir, name);
    const stat = statSync(full);
    if (stat.isDirectory()) {
      entries.push(...collectPythonFiles(full, root));
    } else if (name.endsWith(".py")) {
      const rel = relative(root, full).replace(/\\/g, "/");
      entries.push({ name: `apps/cli/${rel}`, content: readFileSync(full) });
    }
  }
  return entries;
}

/** Build a valid Python zipapp (.pyz) using uncompressed ZIP STORE entries (zero external tools). */
function buildCliPyzBuffer(): Buffer {
  const shebang = Buffer.from("#!/usr/bin/env python3\n", "utf-8");
  const files: Array<{ name: string; content: Buffer }> = [
    { name: "apps/__init__.py", content: Buffer.alloc(0) },
    {
      name: "__main__.py",
      content: Buffer.from("from apps.cli.__main__ import main\nraise SystemExit(main())\n", "utf-8"),
    },
    ...collectPythonFiles(cliDir, cliDir),
  ];

  const localParts: Buffer[] = [shebang];
  const centralParts: Buffer[] = [];
  let offset = shebang.length;

  for (const file of files) {
    const nameBuf = Buffer.from(file.name, "utf-8");
    const checksum = crc32(file.content);
    const size = file.content.length;

    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(20, 4);
    local.writeUInt16LE(0, 6);
    local.writeUInt16LE(0, 8); // STORE
    local.writeUInt16LE(0, 10);
    local.writeUInt16LE(0, 12);
    local.writeUInt32LE(checksum, 14);
    local.writeUInt32LE(size, 18);
    local.writeUInt32LE(size, 22);
    local.writeUInt16LE(nameBuf.length, 26);
    local.writeUInt16LE(0, 28);

    localParts.push(local, nameBuf, file.content);

    const central = Buffer.alloc(46);
    central.writeUInt32LE(0x02014b50, 0);
    central.writeUInt16LE(20, 4);
    central.writeUInt16LE(20, 6);
    central.writeUInt16LE(0, 8);
    central.writeUInt16LE(0, 10);
    central.writeUInt16LE(0, 12);
    central.writeUInt16LE(0, 14);
    central.writeUInt32LE(checksum, 16);
    central.writeUInt32LE(size, 20);
    central.writeUInt32LE(size, 24);
    central.writeUInt16LE(nameBuf.length, 28);
    central.writeUInt16LE(0, 30);
    central.writeUInt16LE(0, 32);
    central.writeUInt16LE(0, 34);
    central.writeUInt16LE(0, 36);
    central.writeUInt32LE(0, 38);
    central.writeUInt32LE(offset, 42);

    centralParts.push(central, nameBuf);
    offset += local.length + nameBuf.length + size;
  }

  const centralDir = Buffer.concat(centralParts);
  const eocd = Buffer.alloc(22);
  eocd.writeUInt32LE(0x06054b50, 0);
  eocd.writeUInt16LE(0, 4);
  eocd.writeUInt16LE(0, 6);
  eocd.writeUInt16LE(files.length, 8);
  eocd.writeUInt16LE(files.length, 10);
  eocd.writeUInt32LE(centralDir.length, 12);
  eocd.writeUInt32LE(offset, 16);
  eocd.writeUInt16LE(0, 20);

  return Buffer.concat([...localParts, centralDir, eocd]);
}

function cliDownload(): Plugin {
  return {
    name: "cedar-cli-download",
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        if (req.url?.split("?")[0] !== downloadPath) return next();
        res.setHeader("Content-Type", "application/octet-stream");
        res.setHeader("Content-Disposition", 'attachment; filename="cedar-cli.pyz"');
        res.setHeader("Cache-Control", "no-cache");
        res.end(buildCliPyzBuffer());
      });
    },
    generateBundle() {
      this.emitFile({ type: "asset", fileName: downloadPath.slice(1), source: buildCliPyzBuffer() });
    },
  };
}

export default defineConfig({
  plugins: [tailwindcss(), cliDownload()],
  server: { proxy },
  preview: { proxy },
});
