// npm is an optional shortcut; Python also launches the app directly.
const { spawnSync } = require('node:child_process');
const path = require('node:path');
const candidates = process.platform === 'win32'
  ? [['py', ['-3']], ['python', []], ['python3', []]]
  : [['python3', []], ['python', []]];
for (const [command, prefix] of candidates) {
  const probe = spawnSync(command, [...prefix, '-c', 'import sys;sys.exit(sys.version_info<(3,11))'], {stdio: 'ignore'});
  if (probe.status !== 0) continue;
  const result = spawnSync(command, [...prefix, path.join(__dirname, '..', 'start.py'), ...process.argv.slice(2)], {stdio: 'inherit'});
  process.exit(result.status ?? 1);
}
console.error('Install Python 3.11 or newer from python.org, then run npm run dev again.');
process.exit(1);
