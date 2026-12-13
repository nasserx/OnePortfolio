"""Exercise the rendered history controls in the same Chromium used for layout tests."""

from html import escape
from pathlib import Path
import re
import subprocess

from tests._auth import authenticate_client
from tests.test_book_value_layout import chromium_browser
from tests.test_financial_baseline import ledger
from tests.test_portfolio_transfers import pair, transfer, buy


def test_shared_history_selection_in_browser(app, pair, chromium_browser, tmp_path):
    transfer(pair)
    buy(pair, pair.a, '10')
    buy(pair, pair.a, '20')
    client = app.test_client()
    authenticate_client(client, pair.uid)
    static = Path(app.static_folder)
    css = '\n'.join((static / 'css' / name).read_text(encoding='utf-8')
                    for name in ('tokens.css', 'base.css', 'components.css', 'app.css'))
    script = (static / 'js/history_selection.js').read_text(encoding='utf-8')
    checks = """
        const historyPanel = document.querySelector('[data-history]');
        const items = [...document.querySelectorAll('[data-history-item]')];
        const all = [...document.querySelectorAll('[data-history-all]')].filter(el => el.offsetWidth);
        const toolbar = document.querySelector('.history-actions');
        const edit = document.querySelector('[data-history-edit]');
        const remove = document.querySelector('[data-history-remove]');
        const check = (value, message) => { if (!value) throw Error(message); };
        try {
            check(items.length === 2 && all.length === 1 && !toolbar.offsetHeight, 'initial controls');
            let edited;
            document.addEventListener('history:edit', e => { edited = e.target; });
            items[0].closest('tr').querySelector('td:nth-child(2)').click();
            check(items[0].checked && all[0].indeterminate && edit.offsetWidth && remove.offsetWidth, 'single');
            edit.click();
            check(edited === items[0], 'edit target');
            all[0].click();
            check(items.every(el => el.checked) && !all[0].indeterminate, 'all');
            check(!edit.offsetWidth && remove.offsetWidth, 'multiple');
            edited = null;
            edit.click();
            check(!edited, 'no bulk edit');
            check(items.every(el => el.getBoundingClientRect().right <= innerWidth), 'checkbox clipped');
            check(document.documentElement.scrollWidth <= innerWidth, 'overflow');
            document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape'}));
            check(!toolbar.offsetHeight && items.every(el => !el.checked), 'escape');
            items[1].click();
            historyPanel.hidden = true;
            queueMicrotask(() => parent.document.body.insertAdjacentHTML('beforeend',
                items[1].checked ? '<b>selection leaked</b>' : '<b>passed</b>'));
        } catch (e) {
            parent.document.body.insertAdjacentHTML('beforeend', '<b>' + e.message + '</b>');
        }
    """
    frames = []
    for layout, url in [('portfolios-page', '/portfolios/'),
                        ('transactions-page', f'/transactions/?asset={pair.a}:BTC')]:
        html = client.get(url).get_data(as_text=True)
        panel = re.search(r'<div class="history-heading".*?</table>\s*</div>', html, re.S).group()
        section = 'asset-history' if layout == 'transactions-page' else 'portfolio-detail'
        for width, theme in [(320, 'dark'), (1400, 'light')]:
            doc = (f'<!doctype html><html data-theme="{theme}"><style>{css}</style>'
                   f'<body class="{layout}"><section data-history class="{section}">{panel}</section>'
                   f'<script>{script}\n{checks}</script></body></html>')
            frames.append(f'<iframe width="{width}" srcdoc="{escape(doc, quote=True)}"></iframe>')
    page = tmp_path / 'history.html'
    page.write_text('<!doctype html><body>' + ''.join(frames), encoding='utf-8')
    result = subprocess.run([
        chromium_browser, '--headless', '--disable-gpu', '--no-first-run',
        '--no-default-browser-check', '--disable-background-networking',
        f'--user-data-dir={tmp_path / "profile"}', '--dump-dom', page.as_uri(),
    ], capture_output=True, text=True, encoding='utf-8', timeout=45)
    assert result.returncode == 0, result.stderr
    assert re.findall(r'<b>(.*?)</b>', result.stdout) == ['passed'] * len(frames)
