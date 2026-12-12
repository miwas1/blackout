import { copyFile, cp, mkdir, readFile, rm, writeFile } from 'node:fs/promises';

const repo = new URL('../', import.meta.url);
const output = new URL('site/dist/', repo);
const changelogUrl = new URL('https://github.com/miwas1/blackout/blob/main/CHANGELOG.md');

const assets = {
  'docs/img/report.png': 'assets/report.png',
  'demos/config/update-buggy.yml': 'examples/gateway-config.yml',
  'demos/tqueue/accept-fixed.yml': 'examples/telemetry.yml',
  'demos/meterd/recharge-fixed.yml': 'examples/meter-retry.yml',
};

for (const demo of ['meter', 'gateway']) {
  for (const variant of ['buggy', 'fixed', 'compare']) {
    for (const ext of variant === 'compare' ? ['html'] : ['html', 'json', 'xml']) {
      const filename = `${demo}-${variant}.${ext}`;
      assets[`docs/demo-report/${filename}`] = `reports/${filename}`;
    }
  }
}

function escapeHtml(text) {
  const entities = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' };
  return text.replace(/[&<>"]/g, (character) => entities[character]);
}

function renderInline(text) {
  return text.replace(/\n[ \t]*/g, ' ')
    .split(/(`[^`]+`|\[[^\]]+\]\([^\s)]+\))/g)
    .map((part, index) => {
      if (index % 2 === 0) return escapeHtml(part);
      if (part.startsWith('`')) return `<code>${escapeHtml(part.slice(1, -1))}</code>`;

      const [, label, href] = part.match(/^\[([^\]]+)\]\(([^\s)]+)\)$/);
      const target = new URL(href, changelogUrl);
      if (target.protocol !== 'http:' && target.protocol !== 'https:') return escapeHtml(label);
      return `<a href="${escapeHtml(target.href)}">${escapeHtml(label)}</a>`;
    }).join('');
}

function renderReleaseNotes(markdown) {
  return markdown.replace(/\r\n/g, '\n').trim().split(/\n\s*\n/).map((block) => {
    if (block.startsWith('# ')) return '';

    const heading = block.match(/^(#{2,5}) (.+)$/);
    if (heading) {
      const level = heading[1].length + 1;
      return `<h${level}>${renderInline(heading[2])}</h${level}>`;
    }
    if (block.startsWith('- ')) {
      const items = block.slice(2).split(/\n- /).map((item) => `<li>${renderInline(item)}</li>`);
      return `<ul>\n${items.join('\n')}\n</ul>`;
    }
    return `<p>${renderInline(block)}</p>`;
  }).filter(Boolean).join('\n');
}

const [guide, changelog] = await Promise.all([
  readFile(new URL('site/public/index.html', repo), 'utf8'),
  readFile(new URL('CHANGELOG.md', repo), 'utf8'),
]);
const releaseNotesMarker = '<!-- release-notes -->';
if (!guide.includes(releaseNotesMarker)) throw new Error('Release notes placeholder missing from the guide');
const releaseNotes = renderReleaseNotes(changelog);

// The output directory contains only generated hosting artifacts.
await rm(output, { recursive: true, force: true });
await cp(new URL('site/public/', repo), output, { recursive: true });
await writeFile(new URL('index.html', output), guide.replace(releaseNotesMarker, () => releaseNotes));

for (const [source, relative] of Object.entries(assets)) {
  const destination = new URL(relative, output);
  await mkdir(new URL('./', destination), { recursive: true });
  await copyFile(new URL(source, repo), destination);
}
console.log('Built Blackout documentation in site/dist/');
