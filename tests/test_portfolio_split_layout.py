"""Measure the Overview split header with the production markup and styles."""

from html import escape
from pathlib import Path
import re
import subprocess

from tests.test_book_value_layout import chromium_browser


def test_split_header_uses_available_card_width(app, chromium_browser, tmp_path):
    css_dir = Path(app.static_folder) / 'css'
    css = '\n'.join((css_dir / name).read_text(encoding='utf-8') for name in (
        'tokens.css', 'base.css', 'components.css', 'app.css',
    ))
    css = re.sub(r'@import [^;]+;', '', css)
    template = app.jinja_env.loader.get_source(app.jinja_env, 'index.html')[0]
    header = re.search(r'<section class="card alloc-panel".*?</div>\s*</div>', template, re.S).group()
    # Enlarge text in the narrow two-column case so wrapping does not depend on OS fonts.
    cases = [(320, 'stack'), (390, 'stack'), (768, 'row'), (1090, 'stack'), (1536, 'row')]
    checks = """
        const box = selector => document.querySelector(selector).getBoundingClientRect();
        const title = box('#split-title');
        const tabs = box('[data-alloc-switch]');
        const header = document.querySelector('.card-header');
        const edge = header.getBoundingClientRect().right - parseFloat(getComputedStyle(header).paddingRight);
        const fits = [...document.querySelectorAll('[role=tab]')].every(button =>
            button.scrollWidth <= button.clientWidth && button.scrollHeight <= button.clientHeight &&
            button.getBoundingClientRect().height >= (innerWidth <= 576 ? 44 : 36));
        const row = title.right < tabs.left && Math.abs(title.top + title.height / 2 - tabs.top - tabs.height / 2) < 1
            && Math.abs(tabs.right - edge) < 1;
        const stack = title.bottom < tabs.top && Math.abs(title.left - tabs.left) < 1
            && (innerWidth > 576 || Math.abs(tabs.right - edge) < 1);
        const layout = fits && tabs.right <= edge + 1 && (row ? 'row' : stack ? 'stack' : 'overlap');
        parent.document.body.insertAdjacentHTML('beforeend', '<b>' + innerWidth + '-' + layout + '</b>');
    """
    frames = []
    for width, _ in cases:
        scale = 'html { font-size: 112.5% }' if width == 1090 else ''
        doc = (f'<!doctype html><style>{css}{scale}</style><main class="page"><div class="overview-hero">'
               f'<div></div>{header}</section></div></main><script>{checks}</script>')
        frames.append(f'<iframe width="{width}" height="240" srcdoc="{escape(doc, quote=True)}"></iframe>')
    page = tmp_path / 'split.html'
    page.write_text('<!doctype html><body>' + ''.join(frames), encoding='utf-8')
    result = subprocess.run([
        chromium_browser, '--headless', '--disable-gpu', '--no-first-run',
        '--no-default-browser-check', '--disable-background-networking',
        f'--user-data-dir={tmp_path / "profile"}', '--dump-dom', page.as_uri(),
    ], capture_output=True, text=True, encoding='utf-8', timeout=45)
    assert result.returncode == 0, result.stderr
    assert sorted(re.findall(r'<b>(.*?)</b>', result.stdout)) == sorted(
        f'{width}-{layout}' for width, layout in cases
    )
