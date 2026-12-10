import { copyFile, cp, mkdir, rm } from 'node:fs/promises';

const repo = new URL('../', import.meta.url);
const output = new URL('site/dist/', repo);

const assets = {
  'docs/img/report.png': 'assets/report.png',
  'docs/demo-report/meter-buggy.html': 'reports/meter-buggy.html',
  'docs/demo-report/meter-fixed.html': 'reports/meter-fixed.html',
  'docs/demo-report/meter-compare.html': 'reports/meter-compare.html',
  'demos/config/update-buggy.yml': 'examples/gateway-config.yml',
  'demos/tqueue/accept-fixed.yml': 'examples/telemetry.yml',
  'demos/meterd/recharge-fixed.yml': 'examples/meter-retry.yml',
};

// The output directory contains only generated hosting artifacts.
await rm(output, { recursive: true, force: true });
await cp(new URL('site/public/', repo), output, { recursive: true });

for (const [source, relative] of Object.entries(assets)) {
  const destination = new URL(relative, output);
  await mkdir(new URL('./', destination), { recursive: true });
  await copyFile(new URL(source, repo), destination);
}
console.log('Built Blackout documentation in site/dist/');
