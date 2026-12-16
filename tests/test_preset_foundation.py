"""Static contracts for the approved redesign and shared Nova roles."""

import re
from pathlib import Path

import pytest

from tests._colour import declarations, theme_tokens


TOKENS_PATH = Path('portfolio_app/static/css/tokens.css')
COMPONENTS_PATH = Path('portfolio_app/static/css/components.css')
CSS_PATHS = tuple(Path('portfolio_app/static/css').glob('*.css'))

LIGHT = {
    'accent': 'oklch(0.938 0.095 122)',
    'accent-foreground': 'oklch(0.21 0.036 175)',
    'background': 'oklch(0.978 0.006 91)',
    'border': 'oklch(0.807 0.013 92)',
    'card': 'oklch(0.982 0.006 91)',
    'card-foreground': 'oklch(0.2 0.035 177)',
    'chart-1': 'oklch(0.33 0.061 173)',
    'chart-2': 'oklch(0.912 0.166 123)',
    'chart-3': 'oklch(0.709 0.061 148)',
    'chart-4': 'oklch(0.59 0.08 195)',
    'chart-5': 'oklch(0.79 0.093 83)',
    'destructive': 'oklch(0.577 0.245 27.325)',
    'foreground': 'oklch(0.2 0.035 177)',
    'input': 'oklch(0.652 0.014 104)',
    'muted': 'oklch(0.95 0.009 105)',
    'muted-foreground': 'oklch(0.444 0.026 166)',
    'popover': 'oklch(0.988 0.005 91)',
    'popover-foreground': 'oklch(0.2 0.035 177)',
    'primary': 'oklch(0.299 0.056 175)',
    'primary-foreground': 'oklch(0.99 0.006 91)',
    'ring': 'oklch(0.46 0.085 168)',
    'secondary': 'oklch(0.938 0.019 130)',
    'secondary-foreground': 'oklch(0.225 0.039 175)',
    'sidebar': 'oklch(0.978 0.006 91)',
    'sidebar-accent': 'oklch(0.938 0.095 122)',
    'sidebar-accent-foreground': 'oklch(0.21 0.036 175)',
    'sidebar-border': 'oklch(0.807 0.013 92)',
    'sidebar-foreground': 'oklch(0.2 0.035 177)',
    'sidebar-primary': 'oklch(0.299 0.056 175)',
    'sidebar-primary-foreground': 'oklch(0.99 0.006 91)',
    'sidebar-ring': 'oklch(0.46 0.085 168)',
}

DARK = {
    'accent': 'oklch(0.36 0.053 162)',
    'accent-foreground': 'oklch(0.958 0.039 120)',
    'background': 'oklch(0.181 0.023 174)',
    'border': 'oklch(0.397 0.027 164)',
    'card': 'oklch(0.233 0.027 174)',
    'card-foreground': 'oklch(0.95 0.012 100)',
    'chart-1': 'oklch(0.63 0.106 175)',
    'chart-2': 'oklch(0.912 0.166 123)',
    'chart-3': 'oklch(0.709 0.061 148)',
    'chart-4': 'oklch(0.59 0.08 195)',
    'chart-5': 'oklch(0.79 0.093 83)',
    'destructive': 'oklch(0.704 0.191 22.216)',
    'foreground': 'oklch(0.95 0.012 100)',
    'input': 'oklch(0.574 0.03 156)',
    'muted': 'oklch(0.29 0.025 170)',
    'muted-foreground': 'oklch(0.798 0.022 146)',
    'popover': 'oklch(0.257 0.017 174)',
    'popover-foreground': 'oklch(0.95 0.012 100)',
    'primary': 'oklch(0.914 0.156 122)',
    'primary-foreground': 'oklch(0.203 0.033 175)',
    'ring': 'oklch(0.872 0.137 122)',
    'secondary': 'oklch(0.308 0.034 170)',
    'secondary-foreground': 'oklch(0.95 0.012 100)',
    'sidebar': 'oklch(0.181 0.023 174)',
    'sidebar-accent': 'oklch(0.36 0.053 162)',
    'sidebar-accent-foreground': 'oklch(0.958 0.039 120)',
    'sidebar-border': 'oklch(0.397 0.027 164)',
    'sidebar-foreground': 'oklch(0.95 0.012 100)',
    'sidebar-primary': 'oklch(0.914 0.156 122)',
    'sidebar-primary-foreground': 'oklch(0.203 0.033 175)',
    'sidebar-ring': 'oklch(0.872 0.137 122)',
}


@pytest.fixture(scope='module')
def tokens_css():
    return TOKENS_PATH.read_text(encoding='utf-8')


@pytest.mark.parametrize(('theme', 'expected'), [('light', LIGHT), ('dark', DARK)])
def test_preset_values_with_approved_dark_text_adjustment(tokens_css, theme, expected):
    actual = theme_tokens(tokens_css, theme)
    assert {name: actual[name] for name in expected} == expected


def test_radius_derivation_matches_generated_shadcn_contract(tokens_css):
    actual = theme_tokens(tokens_css, 'light')
    assert actual['radius'] == '0.625rem'
    assert actual['radius-sm'] == 'calc(var(--radius) * 0.6)'
    assert actual['radius-md'] == 'calc(var(--radius) * 0.8)'
    assert actual['radius-lg'] == 'var(--radius)'
    assert actual['radius-xl'] == 'calc(var(--radius) * 1.4)'
    assert actual['radius-2xl'] == 'calc(var(--radius) * 1.8)'
    assert actual['radius-3xl'] == 'calc(var(--radius) * 2.2)'
    assert actual['radius-4xl'] == 'calc(var(--radius) * 2.6)'


def test_application_has_one_fixed_density_and_no_preference_runtime(tokens_css):
    base_template = Path('portfolio_app/templates/base.html').read_text(encoding='utf-8')
    shell = Path('portfolio_app/static/js/shell.js').read_text(encoding='utf-8')
    combined_runtime = '\n'.join((base_template, shell, tokens_css))

    for obsolete in (
        'op:density',
        'data-density',
        'density-toggle',
        'density-label',
        '--density-scale',
        'Compact density',
        'Comfortable density',
    ):
        assert obsolete not in combined_runtime

    declared = declarations(tokens_css.split(':root {', 1)[1].split('}', 1)[0])
    assert declared['control-h'] == '2.5rem'
    assert declared['row-h'] == '2.75rem'
    assert declared['cell-pad-y'] == '0.625rem'
    assert declared['card-pad'] == '1.25rem'
    touch = tokens_css.split('@media (max-width: 62rem), (any-pointer: coarse)', 1)[1].split('}', 1)[0]
    assert '--control-h: 2.75rem' in touch and '--control-h-sm: 2.75rem' in touch
    assert "localStorage.getItem('op:theme')" in base_template
    assert "theme: 'op:theme'" in shell
    assert 'function readStored' not in shell


def test_system_and_explicit_dark_roles_cannot_drift(tokens_css):
    system = re.findall(
        r':root:not\(\[data-theme="light"\]\)\s*\{([^}]*)\}', tokens_css
    )
    explicit = re.findall(r':root\[data-theme="dark"\]\s*\{([^}]*)\}', tokens_css)
    assert system and explicit
    # Include the later Bootstrap RGB bridge, not just the first role block.
    system_roles = declarations('\n'.join(system))
    explicit_roles = declarations('\n'.join(explicit))
    assert system_roles == explicit_roles


def test_no_invented_or_legacy_palette_tokens_exist(tokens_css):
    forbidden = (
        '--chart-6', '--chart-7', '--chart-other', '--cat-', '--brand-500',
        '--brand-600', '--green-light', '--red-light', '--blue-light', '--n-50',
    )
    for token in forbidden:
        assert token not in tokens_css
    assert not re.search(
        r'--(?:n-\d+|brand-\d+|green-|red-|blue-|amber-|cat-)', tokens_css
    )


def test_chart_tokens_are_visualization_only():
    components = COMPONENTS_PATH.read_text(encoding='utf-8')
    for selector, body in re.findall(r'([^{}]+)\{([^{}]*)\}', components):
        if re.search(r'var\(--chart-[1-5]\)', body):
            assert 'allocation-legend' in selector and 'swatch' in selector

    for path in CSS_PATHS:
        if path == TOKENS_PATH or path == COMPONENTS_PATH:
            continue
        assert not re.search(r'var\(--chart-[1-5]\)', path.read_text(encoding='utf-8'))

    overview_js = Path('portfolio_app/static/js/overview_charts.js').read_text(
        encoding='utf-8'
    )
    assert 'var PALETTE_SIZE = 5;' in overview_js
    assert "cssVar('--chart-other'" not in overview_js
    assert "cssVar('--chart-' + i)" in overview_js
    assert "if (grouped) return this.colors[PALETTE_SIZE - 1]" in overview_js


def test_all_chart_consumers_use_the_official_five_roles(tokens_css):
    light = theme_tokens(tokens_css, 'light')
    dark = theme_tokens(tokens_css, 'dark')
    assert '--portfolio-chart-' not in tokens_css
    # Lift pine against the dark card while retaining the four other swatches.
    assert light['chart-1'] != dark['chart-1']
    assert [light[f'chart-{i}'] for i in range(2, 6)] == [
        dark[f'chart-{i}'] for i in range(2, 6)
    ]

    allowed = ('allocation-legend', 'swatch')
    for path in CSS_PATHS:
        if path == TOKENS_PATH:
            continue
        css = path.read_text(encoding='utf-8')
        for selector, body in re.findall(r'([^{}]+)\{([^{}]*)\}', css):
            if re.search(r'var\(--chart-[1-5]\)', body):
                assert all(part in selector for part in allowed), (
                    f'{path}: {selector.strip()}'
                )

    allowed_js = {'overview_charts.js', 'landing.js'}
    for path in Path('portfolio_app/static/js').glob('*.js'):
        source = path.read_text(encoding='utf-8')
        assert '--portfolio-chart-' not in source
        if '--chart-' in source:
            assert path.name in allowed_js


def test_entity_markers_are_neutral_and_index_independent():
    components = COMPONENTS_PATH.read_text(encoding='utf-8')
    marker = re.search(r'\.marker\s*\{([^}]*)\}', components)
    assert marker
    assert 'var(--muted)' in marker.group(1)
    assert 'var(--muted-foreground)' in marker.group(1)
    assert '--chart-' not in marker.group(1)
    assert 'allocation-marker-' not in components

    macro = Path('portfolio_app/templates/macros/ui.html').read_text(encoding='utf-8')
    marker_macro = re.search(r'macro marker.*?endmacro', macro, re.DOTALL)
    assert marker_macro
    assert 'allocation-marker-' not in marker_macro.group(0)
    assert 'index' not in marker_macro.group(0)

    for name in ('index.html', 'portfolios.html'):
        source = Path('portfolio_app/templates', name).read_text(encoding='utf-8')
        assert not re.search(r'marker\([^)]*,', source)


def test_completed_foundation_has_no_migration_aliases_or_consumers(tokens_css):
    obsolete = {
        'bg-canvas', 'bg-surface', 'bg-raised', 'bg-inset', 'bg-hover',
        'fg-default', 'fg-muted', 'fg-subtle', 'fg-faint', 'fg-on-brand',
        'line-subtle', 'line-default', 'line-strong', 'field-bg',
        'tooltip-bg', 'tooltip-fg', 'brand', 'brand-hover', 'brand-solid',
        'radius-xs', 'shadow-overlay', 'shadow-lift',
    }
    runtime_css = '\n'.join(
        path.read_text(encoding='utf-8')
        for path in Path('portfolio_app/static/css').glob('*.css')
    )
    for alias in obsolete:
        assert f'--{alias}:' not in tokens_css
        assert f'var(--{alias})' not in runtime_css

    assert 'Temporary migration aliases' not in tokens_css
    assert '--bs-body-bg: var(--background)' in tokens_css


def test_icon_sprite_has_unique_consumed_symbols_and_live_aliases():
    sprite_path = Path('portfolio_app/templates/components/icon_sprite.html')
    sprite = sprite_path.read_text(encoding='utf-8')
    symbols = re.findall(r'id="op-icon-([^"]+)"', sprite)
    assert len(symbols) == len(set(symbols))
    assert set(symbols) == {
        'home', 'wallet', 'package', 'search', 'chevron-left',
        'stack', 'chevron-right', 'chevron-down', 'settings', 'logout',
        'moon', 'sun', 'menu', 'x',
        'circle-check', 'alert-circle', 'alert-triangle', 'info-circle',
        'arrow-up-right', 'arrow-right', 'plus',
        'arrow-left', 'folder-plus', 'square-plus', 'dots-vertical', 'edit',
        'deposit', 'withdraw', 'arrows-exchange', 'trash', 'filter',
        'cash-banknote', 'shield-lock', 'broadcast', 'notebook', 'calculator',
        'chart-pie', 'check', 'brand-github', 'mail', 'user',
        'calendar', 'mail-check', 'refresh', 'hourglass',
    }

    consumers = '\n'.join(
        path.read_text(encoding='utf-8')
        for root in (Path('portfolio_app/templates'), Path('portfolio_app/static/js'))
        for path in root.rglob('*')
        if path.is_file() and path.suffix in {'.html', '.js'} and path != sprite_path
    )
    for symbol in symbols:
        assert symbol in consumers, f'op-icon-{symbol} has no consumer'

    shell = Path('portfolio_app/static/js/shell.js').read_text(encoding='utf-8')
    for obsolete in ("gear: 'settings'", "'grid-1x2': 'dashboard'",
                     'ICON_ALIASES', 'arrow-return-right', 'plus-lg',
                     'box-seam', 'wallet2'):
        assert obsolete not in shell
    assert 'data-command-icon="plus"' in consumers


def test_financial_roles_are_isolated_to_financial_value_components():
    allowed_selectors = ('.num--pos', '.num--neg', '.num--income', '.num--flat',
                         '.delta--pos', '.delta--neg', '.delta--flat',
                         '.tx-tab-buy.active', '.tx-tab-sell.active',
                         '.record-type--positive', '.record-type--negative',
                         '.record-type--income', '.record-type--neutral')
    for path in CSS_PATHS:
        if path == TOKENS_PATH:
            continue
        css = path.read_text(encoding='utf-8')
        for selector, body in re.findall(r'([^{}]+)\{([^{}]*)\}', css):
            if 'var(--financial-' in body:
                assert any(name in selector for name in allowed_selectors), (
                    f'{path}: {selector.strip()}'
                )


def test_reusable_css_keeps_raw_colours_in_token_layer():
    literal = re.compile(r'#[0-9a-fA-F]{3,8}\b|\brgba?\(|\boklch\(')
    for path in CSS_PATHS:
        if path == TOKENS_PATH:
            continue
        assert not literal.search(path.read_text(encoding='utf-8')), path
