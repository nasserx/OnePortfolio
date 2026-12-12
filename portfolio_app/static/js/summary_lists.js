/* Shared disclosures and synchronized header scrolling.
 * CSS owns vertical sticking; Bootstrap/Popper owns menu positioning/focus.
 */
(function () {
    'use strict';

    function disclosureState(root) {
        const key = root.dataset.summaryList === 'assets' ? 'txOpen' : 'portfoliosOpen';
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

    function mountDisclosures(root) {
        const {toggles, ids, save} = disclosureState(root);
        const open = new Set(ids);
        for (const id of open) setExpanded(toggles.get(id), true);

        root.addEventListener('click', event => {
            const toggle = event.target.closest('[data-disclosure]');
            if (!toggle) return;
            const id = toggle.dataset.disclosure;
            if (!open.delete(id)) open.add(id);
            setExpanded(toggle, open.has(id));
            save([...open]);
        });
    }

    function mountDeck(root, deck) {
        const controls = root.querySelector('.portfolio-paging');
        const [previous, next] = controls.querySelectorAll('button');
        const toolbar = root.closest('.sticky-page-toolbar')?.querySelector('.page__header');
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
            root.style.setProperty('--page-header-height', `${toolbar?.offsetHeight || 0}px`);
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
            if (toolbar) observer.observe(toolbar);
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
        const pageHeader = root.closest('.sticky-page-toolbar')?.querySelector('.page__header');
        root.dataset.summaryMounted = 'true';
        mountDisclosures(root);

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
            // The toolbar can wrap when filters, zoom or the viewport change.
            // Measure its full box instead of assuming a desktop row height.
            root.style.setProperty('--page-header-height', `${pageHeader?.offsetHeight || 0}px`);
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
            if (pageHeader) observer.observe(pageHeader);
        } else {
            window.addEventListener('resize', resize, {passive: true});
            root.closest('.shell')?.addEventListener('transitionend', resize);
        }
        resize();
    }

    document.querySelectorAll('[data-summary-list]').forEach(mount);
}());
