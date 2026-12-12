/* Shared disclosures and synchronized header scrolling.
 * CSS owns vertical sticking; Bootstrap/Popper owns menu positioning/focus.
 */
(function () {
    'use strict';

    function mountDisclosures(root, deck) {
        const key = root.dataset.summaryList === 'assets' ? 'txOpen' : 'portfoliosOpen';
        const open = new Set();
        const toggles = new Map(Array.from(root.querySelectorAll('[data-disclosure]'),
            toggle => [toggle.dataset.disclosure, toggle]));

        function setOpen(toggle, expanded) {
            const panel = document.getElementById(toggle.getAttribute('aria-controls'));
            if (!panel) return;
            panel.hidden = !expanded;
            toggle.setAttribute('aria-expanded', String(expanded));
            if (!expanded) {
                open.delete(toggle.dataset.disclosure);
                return;
            }
            open.add(toggle.dataset.disclosure);
            if (deck) panel.parentElement.prepend(panel);
        }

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
        if (Array.isArray(restored) && restored.length) {
            for (const id of restored) {
                if (toggles.has(id)) setOpen(toggles.get(id), true);
            }
        }
        if (deck && !open.size && restored?.length !== 0) {
            setOpen(toggles.values().next().value, true);
        }

        root.addEventListener('click', event => {
            const toggle = event.target.closest('[data-disclosure]');
            if (!toggle) return;
            setOpen(toggle, toggle.getAttribute('aria-expanded') !== 'true');
            try {
                sessionStorage.setItem(key, JSON.stringify([...open]));
                sessionStorage.setItem(key + 'Ref', window.location.href);
            } catch {
                // The panel and its accessibility state already reflect the click.
            }
        });
        return () => toggles.get([...open].pop());
    }

    function mountDeck(root, deck) {
        const controls = root.querySelector('.portfolio-paging');
        const [previous, next] = controls.querySelectorAll('button');
        const activeToggle = mountDisclosures(root, deck);
        const toolbar = root.closest('.sticky-page-toolbar')?.querySelector('.page__header');

        function revealSelection() {
            const card = activeToggle();
            if (!card) return;
            const frame = deck.getBoundingClientRect();
            const bounds = card.getBoundingClientRect();
            if (bounds.left < frame.left - 1 || bounds.right > frame.right + 1) {
                deck.scrollTo({left: deck.scrollLeft + bounds.left - frame.left, behavior: 'instant'});
            }
        }

        function resize() {
            root.style.setProperty('--page-header-height', `${toolbar?.offsetHeight || 0}px`);
            revealSelection();
            update();
        }

        function update() {
            const end = deck.scrollWidth - deck.clientWidth;
            controls.hidden = end <= 1;
            previous.disabled = deck.scrollLeft <= 1;
            next.disabled = deck.scrollLeft >= end - 1;
        }
        function step(direction) {
            const width = deck.firstElementChild.offsetWidth;
            const gap = parseFloat(getComputedStyle(deck).columnGap);
            deck.scrollBy({left: direction * (width + gap)});
        }
        previous.addEventListener('click', () => step(-1));
        next.addEventListener('click', () => step(1));
        deck.addEventListener('scroll', update, {passive: true});
        // Browser history can restore a stale horizontal offset after layout.
        window.addEventListener('pageshow', () => requestAnimationFrame(revealSelection));
        root.addEventListener('click', event => {
            if (event.target.closest('[data-disclosure]')) revealSelection();
        });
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
