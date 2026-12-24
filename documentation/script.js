const menu = document.querySelector('#menu');
const links = [...document.querySelectorAll('#toc a')];
const sections = links.map(link => document.querySelector(link.hash));
const header = document.querySelector('header');
const main = document.querySelector('main');

function toggleMenu(open) {
  document.body.classList.toggle('open', open);
  menu.setAttribute('aria-expanded', String(open));
  main.inert = open;
}

menu.addEventListener('click', () => toggleMenu(!document.body.classList.contains('open')));
document.querySelector('.shade').addEventListener('click', () => toggleMenu(false));
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && document.body.classList.contains('open')) {
    toggleMenu(false);
    menu.focus();
  }
});
document.querySelectorAll('a[href^="#"]').forEach(link => {
  link.addEventListener('click', () => toggleMenu(false));
});
matchMedia('(max-width: 800px)').addEventListener('change', () => toggleMenu(false));

function updateSection() {
  const threshold = header.offsetHeight + 50;
  const atEnd = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 2;
  const current = atEnd ? sections.length - 1
    : sections.findLastIndex(section => section.getBoundingClientRect().top <= threshold);
  links.forEach((link, index) => {
    if (index === Math.max(0, current)) link.setAttribute('aria-current', 'location');
    else link.removeAttribute('aria-current');
  });
}

window.addEventListener('scroll', updateSection, { passive: true });
window.addEventListener('resize', updateSection);
window.addEventListener('pageshow', updateSection);
updateSection();

document.querySelectorAll('.code').forEach(block => {
  const button = document.createElement('button');
  const code = block.querySelector('code');
  let reset;
  button.className = 'copy';
  button.setAttribute('aria-live', 'polite');
  button.innerHTML = '<svg aria-hidden="true"><use href="#copy"/></svg><span>Copy</span>';
  block.querySelector('.code-bar').append(button);

  function label(text) {
    button.toggleAttribute('data-copied', text === 'Copied');
    button.querySelector('use').setAttribute('href', text === 'Copied' ? '#check' : '#copy');
    button.querySelector('span').textContent = text;
  }

  button.addEventListener('click', async () => {
    clearTimeout(reset);
    try {
      await navigator.clipboard.writeText(code.textContent);
      label('Copied');
    } catch {
      const selection = window.getSelection();
      selection.selectAllChildren(code);
      label('Select and copy');
    }
    reset = setTimeout(() => label('Copy'), 2200);
  });
});
