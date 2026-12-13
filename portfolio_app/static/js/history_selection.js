(() => {
    'use strict';

    function confirmRemoval(heading, selected, opener) {
        const modal = document.getElementById('removeEntriesModal');
        window.OnePortfolioForms.prepare(modal.id);
        const fields = modal.querySelector('form').elements;
        const { portfolioId, portfolio, symbol } = heading.dataset;
        fields.portfolio_id.value = portfolioId;
        fields.symbol.value = symbol;
        fields.entries.value = selected.map(item => item.value).join(',');

        const counts = new Map();
        for (const item of selected) {
            const type = item.dataset.entryType;
            counts.set(type, (counts.get(type) || 0) + 1);
        }
        const scope = symbol ? `${symbol} in ${portfolio}` : portfolio;
        const quantity = selected.length === 1 ? '1 entry' : `${selected.length} entries`;
        modal.querySelector('[data-history-question]').textContent = `Remove ${quantity} from ${scope}?`;
        modal.querySelector('[data-history-types]').textContent =
            Array.from(counts, ([type, count]) => `${type} × ${count}`).join(' · ');
        modal.querySelector('[data-history-warning]').textContent =
            selected.some(item => item.dataset.transfer) ? 'Transfers will be reversed in both portfolios.'
            : symbol ? 'Cash and asset totals will be recalculated.' : 'Cash and net contributions will be recalculated.';
        window.OnePortfolioDialogs.show(modal, opener);
    }

    for (const history of document.querySelectorAll('[data-history]')) {
        const items = Array.from(history.querySelectorAll('[data-history-item]'));
        if (!items.length) continue;
        const heading = history.querySelector('.history-heading');
        const actions = heading.querySelector('.history-actions');
        const edit = actions.querySelector('[data-history-edit]');
        const all = history.querySelectorAll('[data-history-all]');
        const selected = () => items.filter(item => item.checked);

        function update() {
            const count = selected().length;
            for (const checkbox of all) {
                checkbox.checked = count === items.length;
                checkbox.indeterminate = count > 0 && count < items.length;
            }
            actions.hidden = !count;
            edit.hidden = count !== 1;
            heading.querySelector('.entry-count').hidden = !!count;
            actions.querySelector('[role="status"]').textContent = count ? `${count} selected` : '';
        }

        function selectAll(checked) {
            for (const item of items) item.checked = checked;
            update();
        }

        function clear() {
            const first = selected()[0];
            const fromToolbar = actions.contains(document.activeElement);
            selectAll(false);
            if (fromToolbar) first?.focus();
        }

        history.addEventListener('change', ({ target }) => {
            if (target.matches('[data-history-all]')) selectAll(target.checked);
            if (target.matches('[data-history-item]')) update();
        });
        history.addEventListener('click', event => {
            if (event.target.closest('a, button, input, label, [role="button"]') ||
                event.defaultPrevented || !window.getSelection().isCollapsed) return;
            const item = event.target.closest('tbody tr')?.querySelector('[data-history-item]');
            if (!item) return;
            item.focus({ preventScroll: true });
            item.click();
        });
        edit.addEventListener('click', () => {
            const rows = selected();
            if (rows.length === 1) rows[0].dispatchEvent(new CustomEvent('history:edit', { bubbles: true }));
        });
        actions.querySelector('[data-history-remove]').addEventListener('click', event => {
            const rows = selected();
            if (rows.length) confirmRemoval(heading, rows, event.currentTarget);
        });
        actions.querySelector('[data-history-clear]').addEventListener('click', clear);
        document.addEventListener('keydown', event => {
            if (event.key === 'Escape' && !event.defaultPrevented && !actions.hidden &&
                !window.OnePortfolioOverlays?.blocked() && !document.querySelector('.dropdown-menu.show')) clear();
        });
        new MutationObserver(() => {
            if (history.hidden) selectAll(false);
        }).observe(history, { attributes: true, attributeFilter: ['hidden'] });
        selectAll(false);
        window.addEventListener('pageshow', event => {
            if (event.persisted) selectAll(false);
        });
    }
})();
