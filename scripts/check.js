'use strict';
// Lightweight sanity checks run by `npm run lint` and CI (no extra dependencies).
const fs = require('fs');
const path = require('path');
const root = path.join(__dirname, '..');
let failed = false;
const fail = (msg) => { console.error('✗ ' + msg); failed = true; };
const ok = (msg) => console.log('✓ ' + msg);

for (const file of ['electron/main.js', 'electron/preload.js', 'src/ui-fixes.js', 'scripts/check.js']) {
  try { new (require('vm').Script)(fs.readFileSync(path.join(root, file), 'utf8'), { filename: file }); ok(`${file} parses`); }
  catch (e) { fail(`${file}: ${e.message}`); }
}

const html = fs.readFileSync(path.join(root, 'src/index.html'), 'utf8');
if (!/<title>Windcros<\/title>/.test(html)) fail('src/index.html: missing <title>'); else ok('index.html has a title');
if (html.includes('Open externally')) fail('src/index.html still contains the "Open externally" button'); else ok('no "Open externally" button');
if (!html.includes('allow-same-origin') || !html.includes('allow-popups-to-escape-sandbox')) fail('iframe sandbox flags missing'); else ok('iframe sandbox flags present');

for (const file of ['package.json', 'LICENSE', 'build/icon.png', 'src/ui-fixes.css']) {
  if (!fs.existsSync(path.join(root, file))) fail(`missing ${file}`); else ok(`${file} exists`);
}
process.exit(failed ? 1 : 0);
