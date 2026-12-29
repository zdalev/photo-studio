import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_site_css_has_no_literal_colours():
    css = (ROOT / "static/css/site.css").read_text()
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", css)


def test_templates_have_no_inline_script_or_style():
    for path in (ROOT / "templates").rglob("*.html"):
        html = path.read_text()
        assert not re.search(r"<script(?![^>]*\bsrc=)", html), path
        if "emails" not in path.parts:  # mail clients need inline styles (no CSS file, no CSP)
            assert not re.search(r"\sstyle=", html), path


def test_admin_has_no_inline_style_and_admin_css_no_literal_colours():
    assert "style=" not in (ROOT / "orders/admin.py").read_text()
    css = (ROOT / "static/css/admin.css").read_text()
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", css)
