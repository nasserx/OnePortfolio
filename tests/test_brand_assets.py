"""Integrity contracts for the two-tone allocation browser and device icons."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import re
import pytest
from xml.etree import ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
ICONS = ROOT / 'portfolio_app' / 'static' / 'icons'
TEMPLATES = ROOT / 'portfolio_app' / 'templates'
CSS_ROOT = ROOT / 'portfolio_app' / 'static' / 'css'
GENERATOR_PATH = ROOT / 'scripts' / 'generate_app_icons.py'

_SPEC = importlib.util.spec_from_file_location('generate_app_icons', GENERATOR_PATH)
assert _SPEC and _SPEC.loader
GENERATOR = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(GENERATOR)


def _logo_css_rules():
    """Return every CSS rule capable of targeting a visible brand element."""
    logo_selector = re.compile(
        r'(?<![\w-])\.(?:brand__one|brand)(?![\w-])'
    )
    for path in CSS_ROOT.glob('*.css'):
        source = path.read_text(encoding='utf-8')
        for match in re.finditer(r'([^{}]+)\{([^{}]*)\}', source):
            selectors, declarations = match.groups()
            if logo_selector.search(selectors):
                yield path, selectors.strip(), declarations


def test_master_is_transparent_o_with_separate_allocation_segment():
    source = (ICONS / 'favicon.svg').read_text(encoding='utf-8')
    root = ET.fromstring(source)
    assert root.attrib['viewBox'] == '0 0 64 64'
    assert [part.get('data-brand-mark') for part in root] == ['oneportfolio-o', 'allocation']
    assert all(part.tag.endswith('}path') and 'stroke' not in part.attrib for part in root)
    assert not re.search(r'<(?:image|mask|clipPath|filter|metadata)\b|base64', source)
    assert GENERATOR.inspect_svg(ICONS / 'favicon.svg')['colors'] == ('#011B16', '#16745C')


def test_svg_variants_share_geometry_and_both_colors_contrast_with_tabs():
    master = (ICONS / 'favicon.svg').read_text(encoding='utf-8')
    paths = [part.get('d') for part in ET.fromstring(master)]
    for path, colors in GENERATOR.SVG_VARIANTS.items():
        source = path.read_text(encoding='utf-8')
        backing, *parts = ET.fromstring(source)
        assert backing.tag.endswith('}rect')
        assert backing.get('fill') == GENERATOR.TAB_BACKGROUNDS[colors]
        assert [part.get('d') for part in parts] == paths
        assert source == GENERATOR.svg_variant(master, colors)
        for color in colors:
            for surface in GENERATOR.TARGET_SURFACES[path]:
                assert GENERATOR.contrast_ratio(color, surface) >= 4.5


@pytest.mark.parametrize('scheme,backing', [('light', '#FFFFFF'), ('dark', '#333333')])
def test_tab_contrast_is_preserved_even_on_the_opposite_theme(tmp_path, scheme, backing):
    source = ICONS / f'favicon-{scheme}.svg'
    output = tmp_path / 'tab.png'
    output.write_bytes(GENERATOR.render_png_bytes(source, 16))
    _, _, _, pixels = GENERATOR.decode_png(output)
    assert pixels[8 * 16 + 8] == (*GENERATOR._hex_rgb(backing), 255)
    for x, y in ((3, 8), (12, 4)):
        r, g, b, alpha = pixels[y * 16 + x]
        assert alpha == 255
        assert GENERATOR.contrast_ratio(f'#{r:02x}{g:02x}{b:02x}', backing) >= 4.5


def test_raster_derivatives_are_deterministic_platform_compositions():
    for name, size in GENERATOR.APP_PNGS.items():
        asset = ICONS / name
        opaque = name == 'apple-touch-icon.png'
        assert asset.read_bytes() == GENERATOR.render_app_icon_png_bytes(size, opaque=opaque)
        result = GENERATOR.validate_png(asset, size, installed=True, opaque=opaque)
        assert result['opaque'] == opaque
        assert (result['transparent_pixels'] == 0) == opaque


def test_ico_frames_match_the_canonical_geometry_at_small_sizes(tmp_path):
    inventory = GENERATOR.inspect_ico(ICONS / 'favicon.ico')
    assert [(e['width'], e['height']) for e in inventory] == [(16, 16), (32, 32), (48, 48)]
    for size, path in GENERATOR.extract_ico_pngs(ICONS / 'favicon.ico', tmp_path).items():
        assert path.read_bytes() == GENERATOR.render_png_bytes(ICONS / 'favicon-light.svg', size)
        assert GENERATOR.validate_png(path, size)['transparent_pixels'] > 0


@pytest.mark.parametrize('name,colors', [
    ('light', ('#011B16', '#16745C')),
    ('dark', ('#F0EFE6', '#CDF46E')),
])
def test_reference_sizes_keep_both_segments_and_breaks_clear(tmp_path, name, colors):
    for size in GENERATOR.REFERENCE_SIZES:
        output = tmp_path / f'{name}-{size}.png'
        output.write_bytes(GENERATOR.render_png_bytes(ICONS / f'favicon-{name}.svg', size))
        GENERATOR.validate_png(output, size, colors=colors)


@pytest.mark.parametrize('x,y', [(8, 8), (8, 1), (13, 7)])
def test_smallest_favicon_rejects_a_filled_center_or_closed_break(tmp_path, x, y):
    output = tmp_path / 'icon.png'
    output.write_bytes(GENERATOR.render_png_bytes(ICONS / 'favicon-light.svg', 16))
    _, _, _, pixels = GENERATOR.decode_png(output)
    pixels[y * 16 + x] = (1, 27, 22, 255)
    output.write_bytes(GENERATOR._rgba_to_png(16, 16, pixels))
    with pytest.raises(GENERATOR.IconValidationError, match='loses opening'):
        GENERATOR.validate_png(output, 16)


def test_manifest_references_generated_assets_without_new_platform_claims():
    manifest = json.loads((ICONS / 'site.webmanifest').read_text(encoding='utf-8'))
    assert manifest['name'] == 'OnePortfolio'
    assert manifest['short_name'] == 'OnePortfolio'
    assert manifest['theme_color'] == '#00372d'
    assert manifest['background_color'] == '#f9f8f4'
    assert manifest['icons'] == GENERATOR.manifest_icons()
    assert {i['purpose'] for i in manifest['icons']} == {'any'}
    for icon in manifest['icons']:
        source = icon['src'].split('?')[0]
        relative_source = source[len('/static/'):] if source.startswith('/static/') else source
        assert (
            ROOT / 'portfolio_app' / 'static'
            / relative_source
        ).is_file()


def test_one_shared_wordmark_owns_all_home_links():
    expected_consumers = {
        'base.html',
        'landing.html',
        'auth_base.html',
    }
    actual_consumers = set()
    for template in TEMPLATES.rglob('*.html'):
        source = template.read_text(encoding='utf-8')
        relative = template.relative_to(TEMPLATES).as_posix()
        if "include 'components/logo_mark.html'" in source:
            actual_consumers.add(relative)
        assert 'data-brand-mark' not in source
        if relative != 'components/logo_mark.html':
            assert 'class="brand"' not in source
    assert actual_consumers == expected_consumers


def test_wordmark_has_no_graphic_or_extra_css_decoration():
    component = (TEMPLATES / 'components' / 'logo_mark.html').read_text(encoding='utf-8')
    assert not re.search(r'<(?:svg|img|picture|canvas)\b', component)

    forbidden_properties = re.compile(
        r'(?m)^\s*(?:background(?:-\w+)?|border(?:-\w+)?|box-shadow|'
        r'padding(?:-\w+)?|mask(?:-\w+)?|filter)\s*:'
    )
    rules = list(_logo_css_rules())
    assert rules
    for path, selectors, declarations in rules:
        assert '::before' not in selectors and '::after' not in selectors, (
            f'{path.name}: `{selectors}` adds pseudo-element geometry to the '
            'visible brand contract'
        )
        assert not forbidden_properties.search(declarations), (
            f'{path.name}: `{selectors}` paints or pads the visible logo'
        )


def test_generator_has_no_browser_or_per_size_geometry():
    source = GENERATOR_PATH.read_text(encoding='utf-8')
    assert 'Microsoft Edge' not in source
    assert '--headless' not in source
    assert 'subprocess' not in source
    assert 'MASTER_SVG = ICONS_DIR / "favicon.svg"' in source
    assert 'render_app_icon_png_bytes(' in source
    assert 'app_icon_composition' not in source
    assert 'logo_mark.html' not in source
    assert 'oneportfolio-o' in source
    assert '"--validate-only"' in source


def test_validate_only_contract_accepts_current_generated_assets():
    GENERATOR.validate()


@pytest.mark.parametrize('old,new', [
    ('M34 1', 'M30 1'),
    ('62 28H46', '62 32H46'),
    ('2 14 2 32', '2 14 0 32'),
    ('#16745C', '#011B16'),
    ('data-brand-mark="allocation"', 'data-brand-mark="oneportfolio-o"'),
    ('<svg ', '<svg style="opacity:0" '),
])
def test_validation_rejects_broken_segments_or_palette(old, new):
    master = (ICONS / 'favicon.svg').read_text(encoding='utf-8')
    assert old in master
    with pytest.raises(GENERATOR.IconValidationError):
        GENERATOR.inspect_svg_text(master.replace(old, new), 'broken.svg')
