import {
  cpSync,
  mkdirSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const output = join(root, ".open-next");
const assets = join(output, "assets");

rmSync(output, { force: true, recursive: true });
mkdirSync(output, { recursive: true });
cpSync(join(root, "out"), assets, { recursive: true });
writeFileSync(
  join(output, "worker.js"),
  `export default {
  fetch(request, env) {
    return env.ASSETS.fetch(request);
  },
};
`,
  "utf8",
);

console.log("Static worker saved in .open-next/worker.js");
