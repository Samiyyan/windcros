'use strict';
// Minimal, dependency-free zip extraction for plugin packages.
// Parses local-file headers only (plugins are served from GitHub artifacts
// we control, so no central-directory / exotic compression needed beyond
// DEFLATE and STORE). Enforces a total-size cap and path traversal safety.
const zlib = require('zlib');
const path = require('path');
const fs = require('fs');

const MAX_TOTAL = 8 * 1024 * 1024; // 8 MB unpacked cap

function unzip(buf, dest) {
  let offset = 0;
  const count = buf.readUInt16LE(10) || 0;
  const idx = buf.indexOf(Buffer.from([0x50, 0x4b, 0x01, 0x02]));
  let end = buf.length;
  if (idx !== -1) end = idx; // stop at central directory, robust
  let total = 0;
  for (let i = 0; i < count && offset + 30 <= end; i++) {
    if (buf.readUInt32LE(offset) !== 0x04034b50) break; // not a local header
    const method = buf.readUInt16LE(offset + 8);
    const compSize = buf.readUInt32LE(offset + 18);
    const nameLen = buf.readUInt16LE(offset + 26);
    const extraLen = buf.readUInt16LE(offset + 28);
    const name = buf.toString('utf8', offset + 30, offset + 30 + nameLen);
    offset += 30 + nameLen + extraLen;
    const data = buf.subarray(offset, offset + compSize);
    offset += compSize;
    if (name.endsWith('/')) continue; // directory entry
    const safe = path.posix.normalize(name).replace(/^\/+/, '');
    if (safe.startsWith('..')) throw new Error('Unsafe path in plugin package.');
    total += compSize;
    if (total > MAX_TOTAL) throw new Error('Plugin package exceeds size limit.');
    let out;
    if (method === 0) out = data; // stored
    else if (method === 8) out = zlib.inflateRawSync(data); // deflate
    else throw new Error(`Unsupported compression method in plugin package (${method}).`);
    const filePath = path.join(dest, safe);
    fs.mkdirSync(path.dirname(filePath), { recursive: true });
    fs.writeFileSync(filePath, out);
  }
}

async function extract(zipPath, dest) {
  fs.mkdirSync(dest, { recursive: true });
  const buf = fs.readFileSync(zipPath);
  unzip(buf, dest);
}

module.exports = { extract, unzip };