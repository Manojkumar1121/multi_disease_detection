"""
Security regression tests for HTML escaping in theme.py and dead link removal in app.py.
"""

import theme


def test_theme_escapes_html_in_user_and_banner_text(monkeypatch):
    captured = []

    def fake_markdown(body, unsafe_allow_html=False):
        captured.append(body)

    monkeypatch.setattr(theme.st, "markdown", fake_markdown)
    monkeypatch.setattr(theme.st.sidebar, "markdown", fake_markdown)

    xss_payload = '<script>alert("xss")</script>'
    theme.render_sidebar_header(username=xss_payload)
    theme.render_header(title=xss_payload, subtitle='<img src=x onerror="alert(1)">')
    theme.render_hero_banner(title=xss_payload, subtitle="<b>sub</b>")
    theme.render_banner(title=xss_payload, subtitle="<i>sub</i>", icon="<svg>")
    theme.render_auth_card_header(title=xss_payload)

    assert len(captured) == 5
    for html_out in captured:
        assert "<script>" not in html_out
        assert "<img " not in html_out
        assert "&lt;script&gt;" in html_out


def test_dead_forgot_password_link_removed():
    with open("app.py", "r", encoding="utf-8") as f:
        source = f.read()
    assert 'href="#forgot"' not in source
    assert "Forgot password?" not in source
