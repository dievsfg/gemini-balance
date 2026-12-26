"""The admin UI is English, themed, and shares one header."""

import pathlib
import re

import pytest

APP = pathlib.Path("/app/app")
CJK = re.compile("[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]")
PAGES = ("/keys", "/config", "/logs", "/security")


def test_no_chinese_left_in_the_application():
    offenders = [str(f) for f in APP.rglob("*")
                 if f.suffix in {".py", ".html", ".js", ".css", ".json"} and "vendor" not in f.parts
                 and f.name != "tailwindcss.js" and CJK.search(f.read_text(encoding="utf-8"))]
    assert not offenders, offenders


@pytest.mark.parametrize("path", PAGES)
def test_every_page_has_the_shared_header_and_theme_switch(admin, path):
    html = admin.get(path).text
    assert '<html lang="en">' in html
    assert html.count('class="app-header"') == 1
    assert html.count("data-theme-select") == 1
    assert re.search(rf'<a href="{path}" aria-current="page"', html)
    assert "js/theme.js" in html and "css/app.css" in html


def test_login_page_has_theme_switch_and_no_app_nav(client):
    html = client.get("/").text
    assert "data-theme-select" in html and 'class="app-nav"' not in html
    assert 'name="password"' in html and 'name="otp"' in html


@pytest.mark.parametrize("rule", [
    ".config-section, .provider-config { display: none; }",
    ".config-section.active, .provider-config.active { display: block; }",
    "#validKeys li.selected, #invalidKeys li.selected",
    ".modal.show { display: flex; }",
    ".dropdown-menu.show { display: block; }",
    ".key-content.collapsed",
    ".notification.show",
])
def test_state_rules_the_scripts_depend_on_exist(rule):
    assert rule in (APP / "static/css/app.css").read_text()
