from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
LOGIN_HTML = ROOT / "frontend" / "admin" / "login.html"
INDEX_HTML = ROOT / "frontend" / "admin" / "index.html"


def test_login_page_exposes_account_and_password_recovery_links():
    html = LOGIN_HTML.read_text(encoding="utf-8")

    assert "Create account" in html
    assert "Forgot password?" in html


def test_dashboard_profile_menu_exposes_account_and_password_recovery_links():
    html = INDEX_HTML.read_text(encoding="utf-8")

    assert "Create account" in html
    assert "Forgot password" in html
