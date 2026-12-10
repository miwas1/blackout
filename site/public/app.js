document.documentElement.classList.add('js');

const menuButton = document.querySelector('.menu-trigger');
const sidebar = document.querySelector('.sidebar');
const searchButton = document.querySelector('#open-search');
const searchDialog = document.querySelector('#search-dialog');
const searchField = document.querySelector('#search-field');
const searchResults = document.querySelector('#search-results');
const searchStatus = document.querySelector('#search-status');
const copyStatus = document.querySelector('#copy-status');
const sections = [...document.querySelectorAll('.doc-section')];
const navLinks = [...document.querySelectorAll('.sidebar nav a, .page-outline nav a')];

function setMenu(open) {
  sidebar.classList.toggle('open', open);
  menuButton.setAttribute('aria-expanded', String(open));
}

menuButton.hidden = false;
menuButton.addEventListener('click', () => setMenu(!sidebar.classList.contains('open')));
sidebar.addEventListener('click', (event) => {
  if (event.target.closest('a')) setMenu(false);
});
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape' && sidebar.classList.contains('open')) {
    setMenu(false);
    menuButton.focus();
  }
});

let scrollUpdatePending = false;
function updateActiveSection() {
  let active = sections[0];
  const threshold = document.querySelector('.site-header').getBoundingClientRect().bottom + 110;
  for (const section of sections) {
    if (section.getBoundingClientRect().top > threshold) break;
    active = section;
  }
  for (const link of navLinks) {
    if (link.hash === '#' + active.id) link.setAttribute('aria-current', 'location');
    else link.removeAttribute('aria-current');
  }
  scrollUpdatePending = false;
}

window.addEventListener('scroll', () => {
  if (!scrollUpdatePending) {
    scrollUpdatePending = true;
    requestAnimationFrame(updateActiveSection);
  }
}, { passive: true });
window.addEventListener('resize', updateActiveSection);
updateActiveSection();

async function copyCode(code) {
  if (navigator.clipboard) {
    try {
      await navigator.clipboard.writeText(code.textContent);
      return 'Copied';
    } catch {
      // Keep the code selectable when the browser denies access to the clipboard.
    }
  }
  const selection = window.getSelection();
  const range = document.createRange();
  range.selectNodeContents(code);
  selection.removeAllRanges();
  selection.addRange(range);
  return 'Selected';
}

for (const block of document.querySelectorAll('.code-block')) {
  const code = block.querySelector('code');
  const head = document.createElement('div');
  head.className = 'code-head';
  const label = document.createElement('span');
  label.textContent = block.dataset.language;
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'copy-button';
  button.textContent = 'Copy';
  button.setAttribute('aria-label', 'Copy code block');
  let reset;
  button.addEventListener('click', async () => {
    const status = await copyCode(code);
    button.textContent = status;
    copyStatus.textContent = status === 'Copied' ? 'Code copied to clipboard.' : 'Code selected. Use your copy shortcut.';
    clearTimeout(reset);
    reset = setTimeout(() => { button.textContent = 'Copy'; }, 1800);
  });
  const pre = block.querySelector('pre');
  pre.tabIndex = 0;
  pre.setAttribute('aria-label', block.dataset.language);
  head.append(label, button);
  block.prepend(head);
}

function previewText(text, term) {
  const index = text.toLowerCase().indexOf(term);
  const start = Math.max(0, index - 43);
  const end = Math.min(text.length, start + 140);
  return (start ? '…' : '') + text.slice(start, end).trim() + (end < text.length ? '…' : '');
}

function addHighlight(element, text, term) {
  const index = term ? text.toLowerCase().indexOf(term) : -1;
  if (index < 0) {
    element.textContent = text;
    return;
  }
  const highlight = document.createElement('mark');
  highlight.textContent = text.slice(index, index + term.length);
  element.append(text.slice(0, index), highlight, text.slice(index + term.length));
}

if (typeof searchDialog.showModal === 'function') {
  const index = sections.map((section) => {
    const heading = section.querySelector('h1, h2');
    return {
      target: section.id,
      title: heading.textContent.replace(/\s+/g, ' ').trim(),
      body: section.textContent.replace(/\s+/g, ' ').trim(),
    };
  });

  function showResults() {
    const query = searchField.value.toLowerCase().trim();
    const terms = query.split(/\s+/).filter(Boolean);
    const matches = index.map((entry) => {
      const title = entry.title.toLowerCase();
      const body = entry.body.toLowerCase();
      return { entry, score: terms.every((term) => body.includes(term))
        ? 1 + terms.filter((term) => title.includes(term)).length
        : 0 };
    }).filter((match) => match.score)
      .sort((a, b) => b.score - a.score);
    const visible = matches.slice(0, query ? 10 : 6);
    searchStatus.textContent = query
      ? (matches.length ? matches.length + (matches.length === 1 ? ' matching section' : ' matching sections') : 'No matching sections.')
      : 'Browse guide sections';
    searchResults.replaceChildren();
    for (const { entry } of visible) {
      const item = document.createElement('li');
      const link = document.createElement('a');
      const title = document.createElement('strong');
      const excerpt = document.createElement('small');
      link.href = '#' + entry.target;
      addHighlight(title, entry.title, terms[0]);
      addHighlight(excerpt, previewText(entry.body, terms[0] || ''), terms[0]);
      link.append(title, excerpt);
      item.append(link);
      searchResults.append(item);
    }
  }

  function openSearch() {
    if (searchDialog.open) return;
    searchField.value = '';
    showResults();
    searchDialog.showModal();
    searchField.focus();
  }

  searchButton.hidden = false;
  searchButton.addEventListener('click', openSearch);
  searchField.addEventListener('input', showResults);
  searchField.addEventListener('keydown', (event) => {
    const first = searchResults.querySelector('a');
    if (event.key === 'Enter' && first) first.click();
    if (event.key === 'ArrowDown' && first) {
      event.preventDefault();
      first.focus();
    }
  });
  searchResults.addEventListener('click', (event) => {
    const link = event.target.closest('a');
    if (!link) return;
    searchDialog.close();
    setMenu(false);
  });
  document.addEventListener('keydown', (event) => {
    const editing = event.target instanceof Element &&
      (event.target.matches('input, textarea, select') || event.target.isContentEditable);
    if ((event.key === '/' && !editing) || (event.key.toLowerCase() === 'k' && (event.ctrlKey || event.metaKey))) {
      event.preventDefault();
      openSearch();
    }
  });
}
