/* Shared disclosures and synchronized header scrolling.
 * CSS pins headings; overflowing histories also need a local scroll offset.
 */
(function () {
    'use strict';

    function disclosureState(root) {
        const key = 'portfoliosOpen';
        const toggles = new Map(Array.from(root.querySelectorAll('[data-disclosure]'),
            toggle => [toggle.dataset.disclosure, toggle]));
        let restored;
        try {
            const previous = sessionStorage.getItem(key + 'Ref');
            const navigation = window.performance?.getEntriesByType('navigation')[0];
            if (previous === window.location.href &&
                (navigation?.type === 'reload' || document.referrer === previous)) {
                restored = JSON.parse(sessionStorage.getItem(key));
            } else {
                sessionStorage.removeItem(key);
                sessionStorage.removeItem(key + 'Ref');
            }
        } catch {
            // Persistence is optional when browser storage is unavailable.
        }

        function save(ids) {
            try {
                sessionStorage.setItem(key, JSON.stringify(ids));
                sessionStorage.setItem(key + 'Ref', window.location.href);
            } catch {
                // Selection still works when storage is blocked.
            }
        }

        const ids = Array.isArray(restored) ? restored.filter(id => toggles.has(id)) : [];
        return {toggles, ids, save};
    }

    function setExpanded(toggle, expanded) {
        const panel = document.getElementById(toggle.getAttribute('aria-controls'));
        panel.hidden = !expanded;
        toggle.setAttribute('aria-expanded', String(expanded));
    }

    function mountDeck(root, deck) {
        const controls = root.querySelector('.portfolio-paging');
        const [previous, next] = controls.querySelectorAll('button');
        const {toggles, ids, save} = disclosureState(root);
        const cards = [...toggles.values()];
        // Older sessions may have several open panels, or none.
        let active = Math.max(0, cards.indexOf(toggles.get(ids.pop())));
        setExpanded(cards[active], true);

        function updateControls() {
            previous.disabled = active === 0;
            next.disabled = active === cards.length - 1;
        }

        function revealSelection() {
            if (controls.hidden) return;
            const frame = deck.getBoundingClientRect();
            const bounds = cards[active].getBoundingClientRect();
            if (bounds.left < frame.left - 1 || bounds.right > frame.right + 1) {
                deck.scrollTo({left: deck.scrollLeft + bounds.left - frame.left, behavior: 'instant'});
            }
        }

        function select(index, reveal = true) {
            if (!cards[index] || index === active) return;
            // A swipe can leave the previous portfolio's fixed menu on screen.
            const menu = deck.querySelector('.action-menu__trigger[aria-expanded="true"]');
            if (menu) window.bootstrap.Dropdown.getInstance(menu)?.hide();
            setExpanded(cards[active], false);
            active = index;
            setExpanded(cards[active], true);
            updateControls();
            save([cards[active].dataset.disclosure]);
            if (reveal) revealSelection();
        }

        function resize() {
            controls.hidden = deck.scrollWidth - deck.clientWidth <= 1;
            revealSelection();
            updateControls();
        }

        previous.addEventListener('click', () => select(active - 1));
        next.addEventListener('click', () => select(active + 1));
        root.addEventListener('click', event => {
            const toggle = event.target.closest('[data-disclosure]');
            if (toggle) select(cards.indexOf(toggle));
        });
        deck.addEventListener('show.bs.dropdown', event => {
            const card = event.target.closest('.portfolio-card');
            if (card) select(cards.indexOf(card.querySelector('[data-disclosure]')));
        });
        // Follow a swipe only when it moves the selection out of view.
        // Never scroll the list back against an in-progress gesture.
        deck.addEventListener('scroll', () => {
            if (controls.hidden) return;
            const width = deck.firstElementChild.offsetWidth;
            const stride = width + parseFloat(getComputedStyle(deck).columnGap);
            const first = Math.round(deck.scrollLeft / stride);
            const last = Math.round((deck.scrollLeft + deck.clientWidth - width) / stride);
            select(Math.max(first, Math.min(last, active)), false);
        }, {passive: true});
        window.addEventListener('pageshow', () => requestAnimationFrame(revealSelection));
        if (window.ResizeObserver) {
            const observer = new ResizeObserver(resize);
            observer.observe(deck);
        } else window.addEventListener('resize', resize);
        resize();
    }

    function mount(root) {
        if (root.dataset.summaryMounted) return;
        const header = root.querySelector('[data-summary-header]');
        const body = root.querySelector('[data-summary-body]');
        const deck = !header && root.querySelector('.portfolio-deck');
        if (deck) {
            root.dataset.summaryMounted = 'true';
            mountDeck(root, deck);
            return;
        }
        if (!header || !body) return;
        root.dataset.summaryMounted = 'true';

        function synchronize(source, target) {
            const max = Math.max(0, Math.min(
                source.scrollWidth - source.clientWidth,
                target.scrollWidth - target.clientWidth
            ));
            const left = Math.max(0, Math.min(source.scrollLeft, max));
            if (source.scrollLeft !== left) source.scrollLeft = left;
            if (target.scrollLeft !== left) target.scrollLeft = left;
        }

        header.addEventListener('scroll', function (event) {
            if (event.target === header) synchronize(header, body);
        }, {passive: true});
        body.addEventListener('scroll', function (event) {
            if (event.target === body) synchronize(body, header);
        }, {passive: true});

        function resize() {
            synchronize(body, header);
            root.style.setProperty('--summary-header-height', `${header.parentElement.offsetHeight}px`);
            for (const region of [header, body]) {
                region.tabIndex = region.scrollWidth > region.clientWidth ? 0 : -1;
            }
        }

        if (window.ResizeObserver) {
            const observer = new window.ResizeObserver(resize);
            observer.observe(header);
            observer.observe(body);
            // Font-size changes can alter the minimum track width without
            // changing the viewport, including mobile typography and zoom.
            observer.observe(header.firstElementChild);
            observer.observe(body.firstElementChild);
        } else {
            window.addEventListener('resize', resize, {passive: true});
            root.closest('.shell')?.addEventListener('transitionend', resize);
        }
        resize();
    }

    function mountHistory(history) {
        const table = history.querySelector('.records-table');
        if (!table?.tHead) return;
        const frame = table.parentElement;
        const heading = history.querySelector('.history-heading');
        const columns = table.tHead;

        // Only a horizontally overflowing frame owns its own scroll coordinates.
        // Keep the original thead and checkbox in the table at every width.
        function followToolbar() {
            const distance = heading.getBoundingClientRect().bottom - frame.getBoundingClientRect().top;
            columns.style.top = Math.max(0, distance) + 'px';
        }

        function resize() {
            // Stacked cards keep an accessible but visually clipped thead.
            const stacked = getComputedStyle(columns).position === 'absolute';
            const overflow = !stacked && table.offsetWidth > frame.clientWidth;
            const toolbarHeight = heading.getBoundingClientRect().height;
            const columnHeight = stacked ? 0 : columns.getBoundingClientRect().height;
            frame.classList.toggle('history-fits', !stacked && !overflow);
            frame.style.setProperty('--history-toolbar-height', toolbarHeight + 'px');
            frame.style.setProperty('--history-columns-height', columnHeight + 'px');

            if (overflow) {
                followToolbar();
                window.addEventListener('scroll', followToolbar, {passive: true});
            } else {
                window.removeEventListener('scroll', followToolbar);
                columns.style.removeProperty('top');
            }
        }

        if (window.ResizeObserver) {
            const observer = new ResizeObserver(resize);
            for (const element of [heading, frame, table, columns]) observer.observe(element);
        } else {
            window.addEventListener('resize', resize);
            new MutationObserver(resize).observe(history, {attributes: true, attributeFilter: ['hidden']});
        }
        if (!history.hidden) resize();
    }

    document.querySelectorAll('[data-summary-list]').forEach(mount);
    document.querySelectorAll('[data-history]').forEach(mountHistory);
}());
