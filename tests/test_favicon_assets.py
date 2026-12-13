from html.parser import HTMLParser
import json
from pathlib import Path
import re

from flask import render_template


EXPECTED_ICONS = [
    {
        "href": "/static/icons/favicon.ico",
        "type": "image/x-icon",
        "sizes": "16x16 32x32 48x48",
        "media": None,
    },
    {
        "href": "/static/icons/favicon.svg",
        "type": "image/svg+xml",
        "sizes": "any",
        "media": None,
    },
    {
        "href": "/static/icons/favicon-light.svg",
        "type": "image/svg+xml",
        "sizes": "any",
        "media": "(prefers-color-scheme: light)",
    },
    {
        "href": "/static/icons/favicon-dark.svg",
        "type": "image/svg+xml",
        "sizes": "any",
        "media": "(prefers-color-scheme: dark)",
    },
]


class _IconLinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.icons = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "link" and "icon" in (values.get("rel") or "").split():
            self.icons.append({
                key: values.get(key)
                for key in ("href", "type", "sizes", "media")
            })


def _icons(html):
    parser = _IconLinkParser()
    parser.feed(html)
    return parser.icons


def test_every_rendered_head_uses_the_shared_favicon_declarations(app):
    client = app.test_client()
    rendered = [
        client.get("/").get_data(as_text=True),
        client.get("/login").get_data(as_text=True),
    ]
    with app.test_request_context("/"):
        rendered.append(render_template("base.html"))

    for html in rendered:
        actual = _icons(html)
        assert all('?v=' in icon['href'] for icon in actual)
        for icon in actual:
            response = client.get(icon['href'])
            assert response.status_code == 200
            icon['href'] = icon['href'].split('?')[0]
        assert actual == EXPECTED_ICONS

    for name in ("base.html", "auth_base.html", "landing.html"):
        source = Path("portfolio_app/templates", name).read_text(encoding="utf-8")
        head = source[source.index("<head>"):source.index("</head>")]
        assert head.count("{% include 'components/favicon_links.html' %}") == 1
        assert 'rel="icon"' not in head


def test_favicon_declaration_order_selects_one_theme_variant():
    for scheme, expected_href in (
        ("light", "/static/icons/favicon-light.svg"),
        ("dark", "/static/icons/favicon-dark.svg"),
    ):
        matching = [
            icon
            for icon in EXPECTED_ICONS
            if icon["media"] in (None, f"(prefers-color-scheme: {scheme})")
        ]
        assert matching[-1]["href"] == expected_href
        assert sum(icon["href"] == expected_href for icon in matching) == 1

    assert len({icon["href"] for icon in EXPECTED_ICONS}) == len(EXPECTED_ICONS)


def test_wordmark_has_one_accessible_home_link(app):
    with app.test_request_context("/"):
        wordmark = render_template("components/logo_mark.html")
    assert wordmark.count('<a ') == 1
    assert 'aria-label="OnePortfolio home"' in wordmark
    assert 'href="/"' in wordmark
    assert '<span class="brand__one">One</span>Portfolio' in wordmark
    assert re.sub('<[^>]+>', '', wordmark).strip() == 'OnePortfolio'


def test_every_brand_surface_uses_the_same_shared_mark(app):
    client = app.test_client()
    rendered = [
        client.get("/").get_data(as_text=True),
        client.get("/login").get_data(as_text=True),
    ]
    with app.test_request_context("/"):
        rendered.append(render_template("base.html"))

        wordmark = render_template("components/logo_mark.html")

    # Landing header and footer, login, then desktop and mobile navigation.
    for html, expected in zip(rendered, (2, 1, 2)):
        assert html.count(wordmark) == expected
        assert html.count('class="brand"') == expected
        assert 'brand-logo' not in html


def test_brand_assets_and_metadata_follow_neutral_theme_policy():
    icon_root = Path('portfolio_app/static/icons')
    expected = {
        'favicon.svg': '#FFFFFF',
        'favicon-light.svg': '#FFFFFF',
        'favicon-dark.svg': '#000000',
    }
    for name, colour in expected.items():
        source = (icon_root / name).read_text(encoding='utf-8')
        assert f'data-brand-mark="oneportfolio-growth" fill="{colour}"' in source
        assert 'viewBox="0 0 64 64"' in source
        assert source.count('<path ') == 1
        assert source.count('<rect') == 1
        assert 'data-brand-background' in source
        assert '<mask' not in source
        assert '<image' not in source
        assert not re.search(r'#(?:6A55E8|5B45E8|9D88FF)', source, re.IGNORECASE)

    manifest = json.loads((icon_root / 'site.webmanifest').read_text(encoding='utf-8'))
    assert manifest['theme_color'] == '#00372d'
    assert manifest['background_color'] == '#f9f8f4'
    assert {icon['purpose'] for icon in manifest['icons']} == {'any'}

    for name in ('base.html', 'auth_base.html', 'landing.html'):
        source = Path('portfolio_app/templates', name).read_text(encoding='utf-8')
        assert '<meta name="theme-color" content="#f9f8f4" media="(prefers-color-scheme: light)">' in source
        assert '<meta name="theme-color" content="#071611" media="(prefers-color-scheme: dark)">' in source


def test_platform_links_and_manifest_assets_are_versioned_and_served(app):
    client = app.test_client()
    with app.test_request_context('/'):
        html = render_template('components/favicon_links.html')
    for name in ('apple-touch-icon.png', 'site.webmanifest'):
        href = re.search(r'href="([^" ]*' + re.escape(name) + r'\?v=[^" ]+)"', html).group(1)
        response = client.get(href)
        assert response.status_code == 200
        if name == 'site.webmanifest':
            manifest = json.loads(response.get_data(as_text=True))
            for icon in manifest['icons']:
                assert '?v=' in icon['src']
                image = client.get(icon['src'])
                assert image.status_code == 200
                assert image.mimetype == 'image/png'
