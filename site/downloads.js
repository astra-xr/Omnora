// Download URLs and SHA-256 are pinned in HTML, including when offline or JS is disabled.
const menu = document.querySelector('.menu');
const setMenu = open => {
  menu.setAttribute('aria-expanded', String(open));
  menu.setAttribute('aria-label', open ? '收起导航' : '展开导航');
};
if (CSS.supports('selector(:has(*))')) {
  menu.hidden = false;
  menu.addEventListener('click', () => setMenu(menu.getAttribute('aria-expanded') !== 'true'));
  document.addEventListener('click', event => {
    if (!menu.contains(event.target)) setMenu(false);
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && menu.getAttribute('aria-expanded') === 'true') {
      setMenu(false);
      menu.focus();
    }
  });
}

// The links still lead to the module guides on browsers without native dialogs.
for (const link of document.querySelectorAll('[data-module]')) {
  const dialog = document.getElementById(link.dataset.module);
  if (!dialog?.showModal) continue;
  link.setAttribute('aria-haspopup', 'dialog');
  link.addEventListener('click', event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    dialog.showModal();
    dialog.scrollTop = 0;
  });
}

for (const dialog of document.querySelectorAll('dialog')) {
  dialog.querySelector('button').addEventListener('click', () => dialog.close());
  dialog.addEventListener('click', event => {
    if (event.target === dialog) dialog.close();
  });
}

const preview = document.querySelector('.showcase figure');
if (preview && CSS.supports('selector(:has(*))')) {
  const entries = [...document.querySelectorAll('.scenes details')];
  function show(entry) {
    const image = entry.querySelector('img');
    const selected = preview.querySelector('img');
    selected.src = image.src;
    selected.alt = image.alt;
    for (const other of entries) {
      if (entry !== other) other.open = false;
    }
  }
  for (const entry of entries) {
    entry.addEventListener('toggle', () => {
      if (entry.open) show(entry);
      else if (!entries.some(item => item.open)) show(entries[0]);
    });
  }
  const active = entries.find(item => item.open) || entries[0];
  active.open = true;
  show(active);
  preview.hidden = false;
}

const copy = document.querySelector('.copy');
if (copy) {
  copy.hidden = false;
  copy.addEventListener('click', async () => {
    const code = document.querySelector('[data-digest]');
    const feedback = document.getElementById('feedback');
    try {
      await navigator.clipboard.writeText(code.textContent.trim());
      feedback.textContent = '已复制 SHA-256 校验值。';
    } catch {
      const selection = window.getSelection();
      selection.selectAllChildren(code);
      feedback.textContent = '已选中校验值，请手动复制。';
    }
  });
}
