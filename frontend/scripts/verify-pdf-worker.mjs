import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

export function verifyPdfWorkerFile(frontendRoot = process.cwd()) {
  const workerPath = path.resolve(frontendRoot, "public", "pdf.worker.min.mjs");
  if (!fs.existsSync(workerPath)) {
    return {
      ok: false,
      workerPath,
      reason: `Missing PDF.js worker at ${workerPath}. Run 'pnpm run postinstall' before building.`,
    };
  }
  const size = fs.statSync(workerPath).size;
  if (size <= 0) {
    return {
      ok: false,
      workerPath,
      reason: `Empty PDF.js worker at ${workerPath}. Run 'pnpm run postinstall' before building.`,
    };
  }
  return { ok: true, workerPath, size };
}

const isMain = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (isMain) {
  const result = verifyPdfWorkerFile(process.cwd());
  if (!result.ok) {
    console.error(`[verify-pdf-worker] ${result.reason}`);
    process.exit(1);
  }
  console.log(`[verify-pdf-worker] OK (${result.size} bytes): ${result.workerPath}`);
}
