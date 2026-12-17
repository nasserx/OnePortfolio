"""Submit the actual browser-generated payloads after in-place funding switches."""

from decimal import Decimal
from html import unescape
import json
from pathlib import Path
import re
import subprocess

import pytest

from portfolio_app.calculators import PortfolioCalculator
from tests._auth import authenticate_client
from tests.test_book_value_layout import chromium_browser
from tests.test_financial_baseline import ledger


@pytest.mark.parametrize('kind', ['withdraw', 'deposit'])
def test_invalid_funding_post_restores_mode_and_draft(app, ledger, kind):
    client = app.test_client()
    authenticate_client(client, ledger.uid)
    response = client.post(f'/portfolios/{kind}/{ledger.pid}', data={
        'amount_delta': '0', kind + '_date': '2024-01-02', 'notes': 'Keep this note',
    })
    assert response.status_code == 400
    html = response.get_data(as_text=True)
    assert f'data-funding-mode="{kind}" aria-pressed="true"' in html
    assert f'name="{kind}_date"' in html
    assert 'id="funding_amount-error"' in html
    assert 'Keep this note</textarea>' in html
    assert 'const which = "fundingModal"' in html
    assert not ledger.svc.portfolio_event_repo.get_by_portfolio_id(ledger.pid)


def test_switch_preserves_draft_and_posts_only_the_selected_operation(
        app, ledger, chromium_browser, tmp_path):
    client = app.test_client()
    authenticate_client(client, ledger.uid)
    client.auto_mutation_tokens = False
    html = client.get('/portfolios/').get_data(as_text=True)
    dialog = html[html.index('<div class="modal fade financial-dialog funding-dialog"'):]
    dialog = dialog[:dialog.index('</form>') + len('</form>')] + '</div></div></div>'
    controller = html[html.index('const showFundingDialog ='):html.index('function deletePortfolio(')]
    scripts = Path(app.static_folder) / 'js'
    helpers = '\n'.join((scripts / name).read_text(encoding='utf-8')
                        for name in ('numeric_inputs.js', 'form_feedback.js'))
    checks = """
        const form = document.getElementById('fundingForm');
        const amount = document.getElementById('funding_amount');
        const date = document.getElementById('funding_date');
        const notes = document.getElementById('funding_notes');
        const max = document.getElementById('withdraw_max_btn');
        const opens = [];
        window.OnePortfolioDialogs = {show: modal => opens.push(modal.id)};
        const todayStr = () => '2024-01-02';
        const choose = kind => form.querySelector('[data-funding-mode=' + kind + ']').click();
        const snapshot = () => [form.getAttribute('action'), [...new FormData(form)],
            form.querySelector('[type=submit]').textContent, max.disabled];
        showFundingDialog('withdraw', document.body.dataset.id, 'Baseline');
        amount.value = '1,000.25';
        date.value = '2024-01-01';
        notes.value = 'test draft';
        for (let i = 0; i < 10; i++) { choose('deposit'); choose('withdraw'); }
        choose('deposit');
        const deposit = snapshot();
        choose('withdraw');
        const withdrawal = snapshot();
        document.querySelector('output').textContent = JSON.stringify([opens, deposit, withdrawal]);
    """
    page = tmp_path / 'funding.html'
    page.write_text(f'<!doctype html><meta charset="utf-8"><body data-id="{ledger.pid}">'
                    f'{dialog}<output></output><script>{helpers}\n{controller}\n{checks}</script>',
                    encoding='utf-8')
    result = subprocess.run([
        chromium_browser, '--headless', '--disable-gpu', '--no-first-run',
        '--no-default-browser-check', '--disable-background-networking',
        f'--user-data-dir={tmp_path / "profile"}', '--dump-dom', page.as_uri(),
    ], capture_output=True, text=True, encoding='utf-8', timeout=45)
    assert result.returncode == 0, result.stderr
    opens, deposit, withdrawal = json.loads(unescape(re.search(
        r'<output>(.*?)</output>', result.stdout).group(1)))
    assert opens == ['fundingModal']
    tokens = set()
    for kind, (url, fields, label, max_disabled) in zip(('deposit', 'withdraw'), (deposit, withdrawal)):
        assert url == f'/portfolios/{kind}/{ledger.pid}'
        assert label == f'Record {kind.capitalize()}'
        assert max_disabled == (kind == 'deposit')
        data = dict(fields)
        assert len(fields) == len(data)
        assert data['mutation_token'] and data['mutation_token'] not in tokens
        tokens.add(data['mutation_token'])
        assert data['amount_delta'] == '1,000.25' and data['notes'] == 'test draft'
        assert {k: v for k, v in fields if k.endswith('_date')} == {kind + '_date': '2024-01-01'}
        response = client.post(url, data=data, headers={'X-Requested-With': 'XMLHttpRequest'})
        assert response.get_json()['success']
        expected = Decimal('1000.25') if kind == 'deposit' else Decimal('0')
        assert PortfolioCalculator.get_cash_balance_for_portfolio(ledger.pid) == expected
        assert PortfolioCalculator.get_net_contributions_for_portfolio(ledger.pid) == expected
