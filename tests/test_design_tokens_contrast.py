"""OKLCH-aware contrast guardrails for the canonical preset roles."""

from pathlib import Path

import pytest

from tests._colour import TEXT_MIN, contrast, mix_oklab, resolve, theme_tokens, to_rgb, to_rgba


TOKENS = Path('portfolio_app/static/css/tokens.css')


@pytest.fixture(scope='module')
def css():
    assert TOKENS.exists()
    return TOKENS.read_text(encoding='utf-8')


@pytest.mark.parametrize('theme', ['light', 'dark'])
@pytest.mark.parametrize(
    ('foreground', 'background'),
    [
        ('foreground', 'background'),
        ('card-foreground', 'card'),
        ('popover-foreground', 'popover'),
        ('primary-foreground', 'primary'),
        ('secondary-foreground', 'secondary'),
        ('accent-foreground', 'accent'),
        ('destructive-foreground', 'destructive'),
    ],
)
def test_canonical_text_pairs_meet_wcag_aa(css, theme, foreground, background):
    declared = theme_tokens(css, theme)
    ratio = contrast(resolve(foreground, declared), resolve(background, declared))
    assert ratio >= TEXT_MIN, (
        f'{theme}: --{foreground} on --{background} is {ratio:.2f}:1'
    )


@pytest.mark.parametrize('theme', ['light', 'dark'])
@pytest.mark.parametrize(
    'role',
    ['financial-positive', 'financial-negative', 'financial-income', 'financial-flat'],
)
@pytest.mark.parametrize('surface', ['background', 'card', 'popover'])
def test_financial_text_roles_meet_wcag_aa(css, theme, role, surface):
    declared = theme_tokens(css, theme)
    ratio = contrast(resolve(role, declared), resolve(surface, declared))
    assert ratio >= TEXT_MIN, (
        f'{theme}: --{role} on --{surface} is {ratio:.2f}:1'
    )


@pytest.mark.parametrize('theme', ['light', 'dark'])
def test_shared_portfolio_badge_stronger_fill_retains_contrast(css, theme):
    declared = theme_tokens(css, theme)
    fill = mix_oklab(
        resolve('secondary', declared), resolve('foreground', declared), 0.95,
    )
    assert contrast(resolve('list-foreground', declared), fill) >= TEXT_MIN


@pytest.mark.parametrize('theme', ['light', 'dark'])
def test_muted_text_remains_readable(css, theme):
    declared = theme_tokens(css, theme)
    for surface in ('background', 'card', 'popover'):
        ratio = contrast(
            resolve('muted-foreground', declared), resolve(surface, declared)
        )
        assert ratio >= TEXT_MIN, (
            f'{theme}: --muted-foreground on --{surface} is {ratio:.2f}:1'
        )


@pytest.mark.parametrize('theme', ['light', 'dark'])
@pytest.mark.parametrize('role', [
    'list-foreground', 'list-muted', 'muted-foreground', 'financial-positive',
    'financial-negative', 'financial-income', 'financial-flat',
])
@pytest.mark.parametrize('surface', ['list-background', 'list-surface', 'list-hover'])
def test_summary_and_nested_ledger_text_on_actual_surfaces(css, theme, role, surface):
    declared = theme_tokens(css, theme)
    # These roles are locally linked to the list's secondary text palette.
    for neutral in ('muted-foreground', 'financial-flat'):
        declared[neutral] = 'var(--list-muted)'
    ratio = contrast(resolve(role, declared), resolve(surface, declared))
    assert ratio >= TEXT_MIN, f'{theme}: {role} on {surface}: {ratio:.3f}:1'


def test_charcoal_list_palette_is_explicit_and_scoped(css):
    dark = theme_tokens(css, 'dark')
    expected = dict(zip(
        ['background', 'surface', 'hover', 'border', 'foreground', 'muted'],
        ['#080808', '#101010', '#181818', '#292929', '#bfbfbf', '#888888'],
    ))
    for role, value in expected.items():
        assert dark['list-' + role] == value
    # Positive, negative and income colors keep their global financial roles.
    app = Path('portfolio_app/static/css/app.css').read_text(encoding='utf-8')
    section = app.split('5. DISCLOSURE LIST', 1)[1].split('6. ASSETS TOOLBAR', 1)[0]
    for role in ('positive', 'negative', 'income'):
        assert f'--financial-{role}:' not in section


@pytest.mark.parametrize('theme', ['light', 'dark'])
def test_ledger_dividers_are_visible_on_the_page(css, theme):
    declared = theme_tokens(css, theme)
    page = to_rgb(resolve('background', declared))
    border = to_rgba(resolve('border', declared))
    painted = tuple(round(border[i] * border[3] + page[i] * (1 - border[3])) for i in range(3))
    assert contrast(painted, page) > 1


@pytest.mark.parametrize('theme', ['light', 'dark'])
def test_global_selection_pair_meets_wcag_aa(css, theme):
    declared = theme_tokens(css, theme)
    ratio = contrast(
        resolve('selection-foreground', declared),
        resolve('selection-background', declared),
    )
    assert ratio >= TEXT_MIN, f'{theme}: selection pair is {ratio:.2f}:1'
    assert declared['selection-background'] == 'var(--primary)'
    assert declared['selection-foreground'] == 'var(--primary-foreground)'
    assert declared['caret-color'] == 'var(--foreground)'


@pytest.mark.parametrize('theme', ['light', 'dark'])
@pytest.mark.parametrize('role', ['financial-positive', 'financial-negative'])
def test_transaction_direction_text_is_readable_on_soft_selected_surface(
    css, theme, role,
):
    declared = theme_tokens(css, theme)
    foreground = to_rgb(resolve(role, declared))
    soft_surface = mix_oklab(
        resolve(role, declared),
        resolve('popover', declared),
        0.06 if role == 'financial-positive' else 0.12,
    )
    ratio = contrast(foreground, soft_surface)
    assert ratio >= TEXT_MIN, (
        f'{theme}: --{role} on its soft selected surface is {ratio:.2f}:1'
    )

    if role == 'financial-positive':
        assert soft_surface[1] > soft_surface[0], (
            f'{theme}: positive soft surface drifted out of the green family'
        )
    else:
        assert soft_surface[0] > soft_surface[1], (
            f'{theme}: negative soft surface drifted out of the red family'
        )


@pytest.mark.parametrize('theme', ['light', 'dark'])
def test_transaction_direction_tokens_use_deterministic_oklab_derivation(css, theme):
    declared = theme_tokens(css, theme)
    assert declared['financial-positive-soft'] == (
        'color-mix(in oklab, var(--financial-positive) 6%, var(--popover))'
    )
    assert declared['financial-positive-line'] == (
        'color-mix(in oklab, var(--financial-positive) 32%, var(--popover))'
    )
    assert declared['financial-negative-soft'] == (
        'color-mix(in oklab, var(--financial-negative) 12%, var(--popover))'
    )
    assert declared['financial-negative-line'] == (
        'color-mix(in oklab, var(--financial-negative) 32%, var(--popover))'
    )
