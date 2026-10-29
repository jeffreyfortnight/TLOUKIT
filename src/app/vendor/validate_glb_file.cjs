// Single-file AND batch Khronos validation (bundled validator, offline, no npm).
// Usage: node validate_glb_file.cjs <file.glb> [more.glb ...]  -> JSON array on stdout.
const fs = require('fs');
const path = require('path');
const validator = require('./gltf-validator');
(async () => {
  const files = process.argv.slice(2);
  const out = [];
  for (const file of files) {
    const data = new Uint8Array(fs.readFileSync(file));
    const report = await validator.validateBytes(data, {
      uri: path.basename(file), maxIssues: 0, writeTimestamp: false,
    });
    out.push({
      file: path.basename(file),
      validator: validator.version(),
      errors: report.issues.numErrors,
      warnings: report.issues.numWarnings,
      infos: report.issues.numInfos,
      messages: report.issues.messages.slice(0, 10).map((m) => ({
        code: m.code, severity: m.severity, message: (m.message || '').slice(0, 300),
      })),
    });
  }
  process.stdout.write(JSON.stringify(out));
})().catch((e) => { console.error(String(e)); process.exit(1); });
