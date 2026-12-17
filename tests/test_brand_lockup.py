"""Shared typography, color and fit of the text-only OnePortfolio home link."""

import re
from pathlib import Path

_CSS = Path('portfolio_app/static/css')
_OWNED = {
    'font-size': 'var(--brand-font-size)',
    'font-family': 'var(--font-heading)',
    'font-weight': 'var(--weight-body)',
    'letter-spacing': '-0.027em',
    'color': 'var(--foreground)',
    'white-space': 'nowrap',
    'min-height': '2.75rem',
}


def _rule(css, selector):
    match = re.search(rf'(?<![\w.-]){re.escape(selector)}\s*\{{([^}}]*)\}}', css)
    assert match is not None, f'no `{selector} {{ ... }}` rule found'
    return {
        name.strip(): value.strip()
        for name, value in re.findall(r'([\w-]+)\s*:\s*([^;]+);', match.group(1))
    }


def _components_css():
    return (_CSS / 'components.css').read_text(encoding='utf-8')


def _rem_to_px(value):
    assert value.endswith('rem'), f'expected a rem length, got {value!r}'
    return float(value[:-3]) * 16


def test_the_lockup_declares_every_dimension_it_owns():
    brand = _rule(_components_css(), '.brand')

    for prop, expected in _OWNED.items():
        assert brand.get(prop) == expected, (
            f'`.brand` declares {prop}: {brand.get(prop)!r}, expected '
            f'{expected!r}. This class is the only owner of the lockup\'s '
            f'dimensions; changing one is fine, moving it elsewhere is not.'
        )


def test_only_one_uses_the_accent_in_both_dark_mode_paths():
    accent = _rule(_components_css(), '.brand__one')
    assert accent == {'color': 'var(--wordmark-accent)'}
    tokens = (_CSS / 'tokens.css').read_text(encoding='utf-8')
    assert re.findall(r'--wordmark-accent:\s*([^;]+);', tokens) == [
        '#16745c', 'var(--lime)', 'var(--lime)',
    ]


def test_no_page_stylesheet_restates_the_lockup():
    """One owner means the page stylesheets stay out of it.

    `app.css` and `landing.css` are alternatives — only one loads at a time —
    so a rule in either is invisible from the other, which is exactly how a
    shared component ends up with two different sizes.
    """
    for name in ('app.css', 'landing.css'):
        css = (_CSS / name).read_text(encoding='utf-8')
        for selector in re.findall(r'([^{}]*\.brand[\w-]*[^{},]*)\{([^}]*)\}', css):
            body = selector[1]
            for prop in _OWNED:
                assert prop not in body, (
                    f'{name} sets {prop} on `{selector[0].strip()}`; the '
                    f'lockup is owned by .brand in components.css'
                )


def test_the_lockup_still_fits_the_rows_that_hold_it():
    mark = _rem_to_px(_rule(_components_css(), '.brand')['min-height'])

    rows = {
        'app.css': ('.sidenav__brand', 'height'),
        'landing.css': ('.lp-nav__inner', 'height'),
    }
    for name, (selector, prop) in rows.items():
        css = (_CSS / name).read_text(encoding='utf-8')
        height = _rule(css, selector)[prop]
        if height == 'var(--nav-height)':
            tokens = (_CSS / 'tokens.css').read_text(encoding='utf-8')
            height = _rule(tokens, ':root')['--nav-height']
        row = _rem_to_px(height)
        assert mark <= row, (
            f'the brand mark is {mark:.0f}px inside `{selector}`, which '
            f'reserves {row:.0f}px ({name}). The row would grow to fit it.'
        )
