"""Exercise sender credential selection without connecting to Gmail."""

from pathlib import Path
import runpy

import pytest
from dotenv import dotenv_values
from flask import Flask
from flask_mail import Mail


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(('current', 'legacy', 'expected'), [
    ('new-test-value', None, 'new-test-value'),
    (None, 'legacy-test-value', 'legacy-test-value'),
    ('new-test-value', 'legacy-test-value', 'new-test-value'),
    ('', 'legacy-test-value', 'legacy-test-value'),
    ('   ', 'legacy-test-value', 'legacy-test-value'),
    (None, None, None),
    ('', None, None),
])
def test_gmail_sender_configuration(monkeypatch, current, legacy, expected):
    monkeypatch.setenv('EMAIL_USER', 'sender@example.com')
    for key, value in [('EMAIL_APP_PASSWORD', current), ('EMAIL_PASSWORD', legacy)]:
        if value is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, value)

    # Config reads the environment on import. Keep the shared test app unchanged.
    app = Flask(__name__)
    app.config.from_object(runpy.run_path(str(ROOT / 'config.py'))['Config'])
    sender = Mail().init_app(app)
    assert sender.username == 'sender@example.com'
    assert sender.default_sender == ('OnePortfolio', 'sender@example.com')
    assert sender.password == expected


def test_environment_template_uses_app_password_and_disables_dev_flags():
    template = dotenv_values(ROOT / '.env.example', interpolate=False)
    assert template['EMAIL_USER'] == template['EMAIL_APP_PASSWORD'] == ''
    assert 'EMAIL_PASSWORD' not in template
    assert template['DEV_AUTO_LOGIN'] == template['FLASK_DEBUG'] == '0'
