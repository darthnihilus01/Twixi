import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const cfDir = path.resolve(__dirname, "..");
const repoRoot = path.resolve(cfDir, "../..");
const staticSrc = path.join(repoRoot, "twixi", "portal", "static");
const claySrc = path.join(repoRoot, "twixi", "assets");
const publicDir = path.join(cfDir, "public");

if (!fs.existsSync(path.join(staticSrc, "index.html"))) {
  throw new Error("Run `npm run build` inside web/ before preparing Cloudflare assets.");
}

fs.rmSync(publicDir, { recursive: true, force: true });
fs.mkdirSync(publicDir, { recursive: true });
fs.cpSync(staticSrc, publicDir, { recursive: true });
fs.cpSync(claySrc, path.join(publicDir, "clay-assets"), { recursive: true });
console.log(`Prepared Cloudflare static bundle at ${publicDir}`);
