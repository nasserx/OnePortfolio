"""Final presentation contracts for Settings and passwordless authentication."""

from pathlib import Path
import re

from portfolio_app import db
from portfolio_app.models.user import User
from tests._auth import authenticate_client


ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / 'portfolio_app' / 'templates'
APP_CSS = ROOT / 'portfolio_app' / 'static' / 'css' / 'app.css'
COMPONENTS_CSS = ROOT / 'portfolio_app' / 'static' / 'css' / 'components.css'


def _source(relative_path):
    return (TEMPLATES / relative_path).read_text(encoding='utf-8')


def _rule(css, selector):
    matches = re.findall(re.escape(selector) + r'\s*\{([^}]*)\}', css)
    assert matches, f'missing rule: {selector}'
    return max(matches, key=len)


def test_settings_shell_shares_landscape_and_navigation():
    layout = _source('auth/settings_layout.html')
    for page in ('settings', 'update_email'):
        assert "extends 'auth/settings_layout.html'" in _source(f'auth/{page}.html')
    assert '<nav aria-label="Settings Sections">' in layout
    assert layout.count('class="card settings-panel"') == 1
    assert layout.count('class="settings-landscape surface-engraved"') == 1
    css = APP_CSS.read_text(encoding='utf-8')
    sidebar = _rule(css, '.settings-sidebar-link')
    assert 'color: var(--foreground)' in sidebar
    assert 'border-radius: var(--radius-md)' in sidebar
    active = _rule(css, '.settings-sidebar-link.active')
    assert 'var(--lime)' in active and 'color: var(--pine)' in active
    assert not re.search(r'financial-|chart-|destructive', sidebar + active)


def test_settings_navigation_and_email_form_context(app):
    from tests._html import Document

    with app.app_context():
        user = User(username='Nasser Ali', email='profile@example.com', is_verified=True)
        db.session.add(user)
        db.session.commit()
        uid = user.id
    client = app.test_client()
    authenticate_client(client, uid)
    for tab in ('profile', 'security', 'account', 'unknown'):
        doc = Document(client.get('/settings', query_string={'tab': tab}).text).root
        active = 'profile' if tab == 'unknown' else tab
        buttons = doc.by_class('settings-sidebar-link')
        assert len(buttons) == 3
        for button in buttons:
            assert button.attrs['data-bs-toggle'] == 'tab'
            assert button.attrs['role'] == 'tab'
            assert button.attrs['id'].startswith('tab-')
            key = button.attrs['id'][len('tab-'):]
            assert button.attrs['aria-selected'] == str(key == active).lower()
            panel, = doc.find(lambda n: n.attrs.get('id') == button.attrs['aria-controls'])
            assert panel.attrs['aria-labelledby'] == button.attrs['id']
            classes = panel.attrs['class'].split()
            assert ('active' in classes) == (key == active)
            assert 'fade' not in classes  # Rapid switches must show the target immediately.
        card, = doc.by_class('settings-panel')
        assert card.by_class('user-avatar')[0].text.strip() == 'NA'
        assert all(label in card.text for label in ('Sign-In Method', 'Email Verification Code', 'Update Email'))

    for response in (client.get('/update-email'),
                     client.post('/update-email', data={'email': 'bad-address'})):
        assert response.status_code == 200
        doc = Document(response.text).root
        nav = doc.by_class('settings-sidebar-link')
        assert [item.attrs['href'] for item in nav] == [
            '/settings?tab=profile', '/settings?tab=security', '/settings?tab=account']
        assert nav[1].attrs['aria-current'] == 'location'
        card, = doc.by_class('settings-panel')
        assert 'profile@example.com' in card.text
        assert not card.by_class('settings-danger-zone')
        field, = card.find(lambda n: n.attrs.get('id') == 'email')
        assert 'email-hint' in field.attrs['aria-describedby'].split()
    assert field.attrs['value'] == 'bad-address'
    assert field.attrs['aria-invalid'] == 'true'
    assert 'email-error' in field.attrs['aria-describedby'].split()


def test_settings_without_email_shows_missing_address_and_blocks_deletion(app):
    from tests._html import Document

    with app.app_context():
        user = User(username='No Email', email=None, is_verified=True)
        db.session.add(user)
        db.session.commit()
        uid = user.id
    client = app.test_client()
    authenticate_client(client, uid)
    doc = Document(client.get('/settings?tab=security').text).root
    card, = doc.by_class('settings-panel')
    email, = card.by_class('settings-email')
    assert 'No email address' in email.text
    assert 'None' not in card.text
    assert 'Add and verify an email' in card.text
    assert not card.by_class('settings-verified-badge')
    assert not card.find(lambda n: n.attrs.get('id') == 'btn-show-delete-confirm')


def test_settings_icons_scale_locally_without_changing_shared_icons():
    css = APP_CSS.read_text(encoding='utf-8')
    for selector in ('.settings-section-heading .icon', '.settings-sidebar-link .icon'):
        rule = _rule(css, selector)
        assert re.search(r'width: [0-9.]+em;', rule)
        assert re.search(r'height: [0-9.]+em;', rule)
    shared = _rule(COMPONENTS_CSS.read_text(encoding='utf-8'), '.icon')
    assert 'width: 1rem' in shared and 'height: 1rem' in shared
    assert 'flex: none' in shared and 'width: 100%' not in shared


def test_settings_profile_mutes_only_static_labels_in_rendered_page(app):
    with app.app_context():
        user = User(username='settings_hierarchy', email='hierarchy@example.com', is_verified=True)
        db.session.add(user)
        db.session.commit()
        user_id = user.id
        member_since = user.created_at.strftime('%B %d, %Y')
    client = app.test_client()
    authenticate_client(client, user_id)
    response = client.get('/settings?tab=account&deletion_sent=1')
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    rows = re.findall(r'<dl class="settings-field">(.*?)</dl>', html, re.S)
    assert len(rows) == 3
    for row, label, value in zip(rows, ('Name', 'Email Address', 'Member Since'),
                                 ('settings_hierarchy', 'hierarchy@example.com', member_since)):
        assert f'<dt class="form-label text-muted">{label}</dt>' in row
        assert '<dd class="settings-field-value">' in row
        assert f'<span>{value}</span>' in row
    # The color utility must not spread to values, action titles or real fields.
    assert html.count('text-muted') == 3
    assert 'class="badge badge--secondary settings-verified-badge"' in rows[1]
    assert '<label for="delete-code" class="form-label">Confirmation Code</label>' in html


def test_settings_text_roles_preserve_values_actions_and_feedback_colors():
    css = APP_CSS.read_text(encoding='utf-8')
    for selector, role in {
        '.settings-field-value, .settings-action-title': 'foreground',
        '.settings-action-desc': 'muted-foreground',
        '.settings-danger-summary .icon': 'destructive',
        '.settings-danger-header': 'foreground',
        '.settings-danger-desc, .settings-danger-warning': 'foreground',
    }.items():
        assert f'color: var(--{role})' in _rule(css, selector)
    components = COMPONENTS_CSS.read_text(encoding='utf-8')
    assert 'color: var(--foreground)' in _rule(components, 'label.form-label')
    assert 'color: var(--secondary-foreground)' in _rule(components, '.badge--secondary')
    assert 'color: var(--muted-foreground)' in _rule(components, '.form-text--ok')
    tokens = (APP_CSS.parent / 'tokens.css').read_text(encoding='utf-8')
    assert '--bs-secondary-color: var(--muted-foreground);' in tokens


def test_settings_forms_keep_routes_names_csrf_and_destructive_description():
    template = _source('auth/settings.html')
    for endpoint in (
        'auth.delete_account_request',
        'auth.delete_account_cancel',
        'auth.delete_account_verify',
    ):
        assert f"url_for('{endpoint}')" in template
    assert template.count('name="csrf_token"') == 4
    assert 'name="code"' in template
    assert 'class="btn btn-danger btn-sm"' in template
    assert 'aria-labelledby="delete-account-title"' in template
    assert 'aria-describedby="delete-account-description delete-account-warning"' in template


def test_auth_shell_shares_brand_and_responsive_landscape():
    template = _source('auth_base.html')
    assert 'class="auth-content"' in template
    assert "include 'components/logo_mark.html'" in template
    assert "include 'components/icon_sprite.html'" in template
    assert 'family=Geist:' in template
    assert 'auth__showcase' not in template
    assert 'auth__preview' not in template

    css = APP_CSS.read_text(encoding='utf-8')
    auth = _rule(css, '.auth')
    card = _rule(css, '.auth-content')
    assert 'grid-template-columns: minmax(0, 52.2fr) minmax(0, 47.8fr)' in auth
    assert 'auth-mountains.webp' in _rule(css, '.auth::after')
    assert (APP_CSS.parent.parent / 'art/auth-mountains.webp').is_file()
    assert 'place-self: center' in card
    assert 'background-color: var(--background)' in auth
    assert 'width: min(100%, clamp(24rem, 30vw, 29rem))' in card
    assert '--auth-control: var(--control-h-lg)' in auth
    assert 'min-height: var(--auth-control)' in _rule(css, '.btn-auth')
    assert 'min-height: var(--auth-control)' in _rule(css, '.auth-form .form-control-auth')
    assert not re.search(r'#[0-9a-f]{3,8}\b|(?:oklch|rgba?)\(', auth + card, re.I)


def test_passwordless_auth_forms_use_shared_fields_and_accessible_labels():
    login = _source('auth/login.html')
    verify = _source('auth/verify_code.html')
    reauth = _source('auth/reauthenticate.html')
    update = _source('auth/update_email.html')

    assert '<label class="form-label" for="email">Email Address</label>' in login
    assert 'name="password"' not in login
    assert 'name="email"' in login
    assert 'name="csrf_token"' in login
    assert '<label class="form-label auth-code-label" for="code">Verification Code</label>' in verify
    assert 'autocomplete="one-time-code"' in verify
    assert "digits.length === 6" in verify
    assert 'Send New Code' in verify
    assert 'Confirm It’s You' in reauth
    assert 'Send Code' in reauth
    assert 'New Email Address' in update
    assert 'name="email"' in update
    assert "url_for('auth.update_email')" in update


def test_auth_status_and_rate_limit_use_shared_contracts_and_title_case():
    login = _source('auth/login.html')
    verify = _source('auth/verify_code.html')
    rate_limit = _source('errors/rate_limit.html')
    assert 'role="alert"' in login
    assert 'role="alert"' in verify
    assert 'alert-dismissible fade show' in login
    assert 'Rate Limit Reached' in rate_limit
    assert 'Slow Down for a Moment' in rate_limit
    assert 'Back Home' in rate_limit
    assert "extends 'auth_base.html'" in rate_limit
    assert "url_for('dashboard.index')" in rate_limit


def test_scoped_templates_use_tabler_macro_without_bootstrap_icons_or_raw_svg():
    sources = '\n'.join(
        _source(path)
        for path in (
            'auth/settings_layout.html',
            'auth/settings.html',
            'auth/update_email.html',
            'auth/login.html',
            'auth/verify_code.html',
            'auth/reauthenticate.html',
            'errors/rate_limit.html',
        )
    )
    assert 'bi-' not in sources
    assert '<svg' not in sources
    assert "from 'macros/icons.html' import icon" in sources


def test_scoped_css_uses_canonical_roles_without_raw_component_colours():
    css = APP_CSS.read_text(encoding='utf-8')
    scoped = css.split('7. SETTINGS', 1)[1].split('9. RECORD SUB-TABLES', 1)[0]
    assert not re.search(r'#[0-9a-f]{3,8}\b|(?:oklch|rgba?)\(', scoped, re.I)
    for legacy in (
        '--bg-canvas', '--fg-default', '--fg-muted', '--fg-subtle',
        '--field-border', '--field-bg-disabled', '--nav-active-bg',
        '--nav-active-fg', '--brand', '--intro-wash',
    ):
        assert legacy not in scoped
