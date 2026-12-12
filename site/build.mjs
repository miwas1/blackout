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

// The English guide is the source. Each translation in site/i18n/ keeps its markup, links and
// code exactly, so the build checks that before publishing it under /<code>/.
const siteUrl = 'https://blackout-docs.amplify.app/';
const languages = [
  { code: 'en', name: 'English', label: 'Language', source: 'site/public/index.html', dir: '' },
  { code: 'fr', name: 'Français', label: 'Langue', source: 'site/i18n/fr.html', dir: 'fr/' },
  { code: 'de', name: 'Deutsch', label: 'Sprache', source: 'site/i18n/de.html', dir: 'de/' },
  { code: 'ja', name: '日本語', label: '言語', source: 'site/i18n/ja.html', dir: 'ja/' },
];
const markers = {
  alternates: '<!-- alternates -->',
  switcher: '<!-- language-switch -->',
  releaseNotes: '<!-- release-notes -->',
};

function skeleton(html) {
  // A translation adds one paragraph saying the release notes are in English.
  const page = html.replace(/(<h2 id="release-notes-title">[\s\S]*?<\/h2>)\s*<p>[\s\S]*?<\/p>(\s*<!-- release-notes -->)/, '$1$2');
  const all = (pattern, group = 1) => [...page.matchAll(pattern)].map((match) => match[group]);
  return {
    'start tags': all(/<([a-z][a-z0-9]*)\b/gi),
    ids: all(/\sid="([^"]*)"/g),
    'links and sources': all(/\s(?:href|src)="([^"]*)"/g),
    'code blocks': all(/<(pre|code)\b[^>]*>([\s\S]*?)<\/\1>/g, 2),
    'kbd keys': all(/<kbd>([\s\S]*?)<\/kbd>/g),
  };
}

function checkTranslation(language, html, english) {
  const problems = [];
  if (!html.includes(`<html lang="${language.code}">`)) problems.push(`missing <html lang="${language.code}">`);
  for (const marker of Object.values(markers)) {
    if (html.split(marker).length !== 2) problems.push(`${marker} must appear exactly once`);
  }
  const ours = skeleton(html);
  for (const [name, expected] of Object.entries(skeleton(english))) {
    const found = ours[name];
    const index = expected.findIndex((value, position) => value !== found[position]);
    if (index >= 0 || found.length !== expected.length) {
      const at = index >= 0 ? index : Math.min(found.length, expected.length);
      problems.push(`${name} differ at #${at}: expected ${JSON.stringify(expected[at])}, found ${JSON.stringify(found[at])}`);
    }
  }
  if (problems.length) throw new Error(`${language.source} does not match the English guide:\n  ${problems.join('\n  ')}`);
}

// Pages in /<code>/ reach the shared files one folder up.
function relocate(html) {
  return html.replace(/(\s(?:href|src)=")(?![#/]|[a-z][a-z0-9+.-]*:)([^"]*)"/gi, (match, attribute, url) => `${attribute}../${url}"`);
}

function alternates(current) {
  const links = languages.map((language) =>
    `<link rel="alternate" hreflang="${language.code}" href="${siteUrl}${language.dir}">`);
  return [`<link rel="canonical" href="${siteUrl}${current.dir}">`, ...links,
    `<link rel="alternate" hreflang="x-default" href="${siteUrl}">`].join('\n  ');
}

function switcher(current, prefix) {
  const items = languages.map((language) => {
    const href = prefix + language.dir || './';
    const currentPage = language === current ? ' aria-current="page"' : '';
    return `<li><a href="${href}" hreflang="${language.code}" lang="${language.code}" data-lang="${language.code}"${currentPage}>${language.name}</a></li>`;
  });
  return `<details class="lang-menu">
          <summary aria-label="${escapeHtml(`${current.label}: ${current.name}`)}"><span class="lang-icon" aria-hidden="true"></span><span>${current.code.toUpperCase()}</span></summary>
          <ul>
            ${items.join('\n            ')}
          </ul>
        </details>`;
}

const [changelog, ...sources] = await Promise.all([
  readFile(new URL('CHANGELOG.md', repo), 'utf8'),
  ...languages.map((language) => readFile(new URL(language.source, repo), 'utf8')),
]);
const english = sources[0];
const releaseNotes = renderReleaseNotes(changelog);

// The output directory contains only generated hosting artifacts.
await rm(output, { recursive: true, force: true });
await cp(new URL('site/public/', repo), output, { recursive: true });
for (const [index, language] of languages.entries()) {
  const translated = language.code !== 'en';
  checkTranslation(language, sources[index], english);
  const page = (translated ? relocate(sources[index]) : sources[index])
    .replace(markers.alternates, () => alternates(language))
    .replace(markers.switcher, () => switcher(language, translated ? '../' : ''))
    .replace(markers.releaseNotes, () => translated ? `<div lang="en">\n${releaseNotes}\n</div>` : releaseNotes);
  await mkdir(new URL(language.dir, output), { recursive: true });
  await writeFile(new URL(`${language.dir}index.html`, output), page);
}

for (const [source, relative] of Object.entries(assets)) {
  const destination = new URL(relative, output);
  await mkdir(new URL('./', destination), { recursive: true });
  await copyFile(new URL(source, repo), destination);
}
console.log(`Built Blackout documentation in site/dist/ (${languages.map((language) => language.code).join(', ')})`);
