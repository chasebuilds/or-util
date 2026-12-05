import re

import pytest
from helpers import Builder, hm, policy, rich

from or_util.html_report import to_html
from or_util.quality import RULES


@pytest.fixture(scope="module")
def html():
    b = rich()
    b.case("X<1>", surgeon="S<9>", service="Ortho <b>&", room="OR9", io=("08:00", "09:00"))
    b.case("<script>x", surgeon="S8", room="OR8", io=("08:00", "09:00"), incision=hm("07:00"))
    b.case("Y9", surgeon="S7", room="OR7", cancelled=True, reason="<i>ill</i>")
    return to_html(b.run(policy(org_name="Test <b>&Co")))


def test_document_shell(html):
    assert html.startswith("<!doctype html>")
    assert '<html lang="en">' in html and "<title>OR utilization: " in html
    assert 'name="viewport"' in html


def test_self_contained_no_external_references(html):
    assert not re.search(r"<script[^>]+src=", html)
    assert "<link" not in html and "@import" not in html
    assert not re.search(r"""(src|href)\s*=\s*["']https?:""", html)
    assert "url(http" not in html
    urls = set(re.findall(r"https?://[^\s\"'<>)]+", html))
    assert urls <= {"http://www.w3.org/2000/svg"}


def test_text_is_escaped(html):
    assert "Test &lt;b&gt;&amp;Co" in html and "<b>&Co" not in html
    assert "<script>x" not in html and "&lt;script&gt;x" in html
    assert "S<9>" not in html and "&lt;i&gt;ill&lt;/i&gt;" in html


@pytest.mark.parametrize("section", ["overview", "rooms", "blocks", "estimates", "flags"])
def test_sections_and_nav(html, section):
    assert f'<section id="{section}"' in html and f'href="#{section}"' in html


@pytest.mark.parametrize("key", ["surgeon", "procedure"])
def test_accuracy_filter_buttons_and_rows(html, key):
    assert f'data-k="{key}"' in html and f'<tr data-d="{key}">' in html


@pytest.mark.parametrize("rule", list(RULES))
def test_rule_table_lists_every_rule(html, rule):
    assert rule in html


def test_charts_present(html):
    assert html.count("<svg") == 3
    for label in ("Room utilization by room", "Block utilization by owner",
                  "Booking bias by surgeon"):
        assert f'aria-label="{label}"' in html


def test_measures_are_labelled_not_official(html):
    assert "modeled on common perioperative measures" in html and "not an official" in html


def test_theme_toggle_and_dark_mode(html):
    assert 'id="theme"' in html and "prefers-color-scheme:dark" in html
    assert "backdrop-filter" in html


def test_footer_names_the_tool(html):
    assert "<footer>or-util 0.1.0." in html


def test_empty_input_renders():
    out = to_html(Builder().run())
    assert out.count("<svg") == 0 and "no usable window" in out


def test_flag_filter_buttons_only_for_rules_that_fired():
    b = Builder()
    b.case("X", io=("08:00", "09:00"))
    b.case("X", io=("08:00", "09:00"))
    out = to_html(b.run())
    assert 'data-k="OR009"' in out and 'data-k="OR002"' not in out
