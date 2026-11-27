// 캔버스 보드를 PNG로 렌더링합니다. 사용: node docs/design/tools/render_canvas.mjs [보드 이름 접두어]
// 입력: docs/design/canvas/{canvas.json,*.dc.html,_runtime/} · 출력: docs/design/canvas/shots/{page}/{board}.png
import { createRequire } from 'module';
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';
const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, '../../..');
const require = createRequire(path.join(root, 'frontend/package.json'));
const { chromium } = require('@playwright/test');
const dir = path.join(root, 'docs/design/canvas');
const out = path.join(dir, 'shots');
const only = process.argv[2];
const canvas = JSON.parse(fs.readFileSync(path.join(dir, 'canvas.json'), 'utf8'));
const browser = await chromium.launch();
for (const [file, b] of Object.entries(canvas.boards)) {
  if (only && !file.startsWith(only)) continue;
  const page = await browser.newPage({ viewport: { width: b.w, height: b.h } });
  const errs = [];
  page.on('pageerror', (e) => errs.push(String(e).slice(0, 120)));
  await page.goto('file://' + path.join(dir, file));
  await page.waitForTimeout(1800);
  fs.mkdirSync(path.join(out, b.page || 'user'), { recursive: true });
  await page.screenshot({ path: path.join(out, b.page || 'user', file.replace('.dc.html', '.png')) });
  console.log(file, errs[0] ? 'ERROR ' + errs[0] : 'ok');
  await page.close();
}
await browser.close();
