"""Static contracts for the preset's Geist and Tabler identity."""

import re
from pathlib import Path

from portfolio_app import db
from portfolio_app.models.user import User
from tests._auth import authenticate_client


ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / 'portfolio_app' / 'templates'
STATIC = ROOT / 'portfolio_app' / 'static'
TOKENS = STATIC / 'css' / 'tokens.css'
SPRITE = TEMPLATES / 'components' / 'icon_sprite.html'
ICON_MACRO = TEMPLATES / 'macros' / 'icons.html'


def _sources(root, suffixes):
    return [
        path for path in root.rglob('*')
        if path.is_file() and path.suffix in suffixes
    ]


def test_all_shells_load_geist_variable_range_for_intermediate_weights():
    expected = (
        'https://fonts.googleapis.com/css2?'
        'family=DM+Serif+Display&family=Geist:wght@400..700&display=swap'
    )
    for name in ('base.html', 'auth_base.html', 'landing.html'):
        source = (TEMPLATES / name).read_text(encoding='utf-8')
        assert expected in source
        assert 'family=Inter' not in source

    tokens = TOKENS.read_text(encoding='utf-8')
    assert '--font-sans: "Geist", ui-sans-serif, system-ui' in tokens
    assert '--font-heading: "DM Serif Display", Georgia, serif;' in tokens
    assert '--bs-body-font-family: var(--font-sans);' in tokens


def test_chart_typography_consumes_the_shared_font_token():
    for name in ('overview_charts.js', 'landing.js'):
        source = (STATIC / 'js' / name).read_text(encoding='utf-8')
        assert "window.Chart.defaults.font.family = cssVar('--font-sans');" in source
        assert 'Inter' not in source


def test_bootstrap_icon_font_and_consumers_are_fully_removed():
    paths = _sources(TEMPLATES, {'.html'}) + _sources(STATIC, {'.css', '.js'})
    combined = '\n'.join(path.read_text(encoding='utf-8') for path in paths)
    assert 'bootstrap-icons' not in combined
    assert not re.search(r'\bbi-[a-z0-9-]+\b', combined)
    assert not re.search(r'\.bi\b', combined)


def test_icon_macro_owns_tabler_geometry_and_accessibility_contract():
    source = ICON_MACRO.read_text(encoding='utf-8')
    for contract in (
        'viewBox="0 0 24 24"',
        'fill="none"',
        'stroke="currentColor"',
        'stroke-width="2"',
        'stroke-linecap="round"',
        'stroke-linejoin="round"',
        'focusable="false"',
        'role="img" aria-label="{{ label }}"',
        'aria-hidden="true"',
    ):
        assert contract in source


def test_sprite_symbols_are_unique_and_every_reference_resolves():
    sprite = SPRITE.read_text(encoding='utf-8')
    symbols = re.findall(r'<symbol id="op-icon-([a-z0-9-]+)"', sprite)
    assert len(symbols) == len(set(symbols))
    assert symbols

    references = set()
    for path in _sources(TEMPLATES, {'.html'}):
        if path in {SPRITE, ICON_MACRO}:
            continue
        source = path.read_text(encoding='utf-8')
        references.update(re.findall(r"icon\('([a-z0-9-]+)'", source))
        # Only empty-state icon arguments and standalone marketing tuples;
        # unrelated macro arguments (e.g. summary_header) are not icon IDs.
        references.update(re.findall(
            r"(?:\bempty_state|^\s*)\('([a-z0-9-]+)', '[^']+',", source, re.M,
        ))
        references.update(re.findall(
            r"\('[^']+',\s*'([a-z0-9-]+)',\s*'[^']+'\)",
            source,
        ))

    shell = (STATIC / 'js' / 'shell.js').read_text(encoding='utf-8')
    references.update(re.findall(r"icon: '([a-z0-9-]+)'", shell))
    references.update(re.findall(r"create\('([a-z0-9-]+)'", (
        STATIC / 'js' / 'main.js'
    ).read_text(encoding='utf-8')))
    assert references == set(symbols)


def test_authenticated_navigation_labels_controls_and_icons(app):
    with app.app_context():
        user = User(
            username='sidebar_icon_contract',
            email='sidebar-icons@example.com',
            is_verified=True,
        )
        db.session.add(user)
        db.session.commit()
        user_id = user.id

    client = app.test_client()
    authenticate_client(client, user_id)
    response = client.get('/')
    assert response.status_code == 200

    html = response.get_data(as_text=True)
    nav = re.search(r'<nav class="sidenav__nav">(.*?)</nav>', html, re.S)
    assert nav
    assert html.count('data-nav-open-toggle') == 1
    assert 'aria-controls="sidenav"' in html
    # Bootstrap's lg utilities start at 992px, still inside our mobile drawer.
    toggle = re.search(r'<button[^>]+data-sidebar-toggle[^>]*>', html)
    assert toggle and 'sidenav__collapse' in toggle[0]
    assert 'd-lg-' not in toggle[0] and 'd-none' not in toggle[0]
    assert 'data-palette-open' in html
    assert 'class="mobile-header"' in html

    symbols = set(re.findall(
        r'<symbol id="(op-icon-[a-z0-9-]+)"',
        html,
    ))
    expected = {
        'Overview': 'op-icon-home',
        'Portfolios': 'op-icon-stack',
        'Assets': 'op-icon-package',
    }

    for label, expected_symbol in expected.items():
        link = re.search(
            rf'<a\b[^>]*data-label="{label}"[^>]*>(.*?)</a>',
            nav.group(1),
            re.S,
        )
        assert link, f'missing rendered {label} navigation item'
        assert f'aria-label="{label}"' in link.group(0)  # accessible when collapsed
        reference = re.search(r'<use href="#([^"]+)"></use>', link.group(1))
        assert reference, f'missing rendered {label} icon reference'
        assert reference.group(1) == expected_symbol
        assert expected_symbol in symbols


def test_dynamic_icons_use_the_same_sprite_name_contract():
    shell = (STATIC / 'js' / 'shell.js').read_text(encoding='utf-8')
    assert "window.OnePortfolioIcons = Object.freeze({ create: createIcon });" in shell
    assert "use.setAttribute('href', '#op-icon-' + name);" in shell
    # Shared general feedback uses semantic Alert markup without adding a
    # decorative icon or introducing an alternative icon renderer.
    feedback = (STATIC / 'js' / 'form_feedback.js').read_text(encoding='utf-8')
    assert "node.className = 'alert alert-danger mb-3 d-none'" in feedback
    assert "node.setAttribute('role', 'alert')" in feedback
    assert 'OnePortfolioIcons.create' not in feedback
    assert 'ICON_ALIASES' not in shell


def test_raw_svg_geometry_is_centralized():
    raw_svg_templates = []
    for path in _sources(TEMPLATES, {'.html'}):
        source = path.read_text(encoding='utf-8')
        if '<svg' in source:
            raw_svg_templates.append(path.relative_to(TEMPLATES).as_posix())
    assert sorted(raw_svg_templates) == [
        'components/icon_sprite.html',
        'components/logo_mark.html',
        'macros/icons.html',
    ]
