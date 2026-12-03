"""The distributable investigation must agree byte-for-byte with real checks."""
from pathlib import Path
from html.parser import HTMLParser
import socket
import re

import pytest

pytest.importorskip("gymnasium")

from cases.lab.build import build_html, evidence, sample_csvs, teaching_cases

ROOT = Path(__file__).resolve().parents[1]


def test_preserved_case_and_casebook():
    data = evidence()
    oracle = data["oracle"]
    assert oracle["rows"][0]["reference"] == 10000
    assert oracle["rows"][-1]["reported"] == 160000
    assert oracle["rows"][-1]["reference"] == 10000
    assert oracle["ledger"]["evidence"]["first_bad_bar"] == 11
    assert sum(len(row["fills"]) for row in oracle["rows"]) == 8
    assert oracle["drawdown"]["reference"] == pytest.approx(-0.2)
    assert "self.balance +=" in oracle["source"][1]["text"]
    assert [
        (case["ledger"]["verdict"], case["lookahead"]["verdict"])
        for case in data["casebook"]
    ] == [("FAIL", "PASS"), ("PASS", "PASS"), ("FAIL", "PASS"), ("PASS", "FAIL")]


def test_case_answers_do_not_match_choice_positions():
    cases = list(teaching_cases())
    template = (ROOT / "cases/lab/template.html").read_text(encoding="utf-8")
    choices = re.findall(r'<input type="radio" name="defect" value="([^"]+)"', template)
    assert choices == ["principal", "future", "fees", "clean"]
    assert [case["title"].split(": ")[0] for case in cases] == list("ABCD")
    answers = [case["answer"] for case in cases]
    assert sorted(answers) == sorted(choices)
    assert all(answer != choice for answer, choice in zip(answers, choices))


def test_committed_lab_is_current_and_offline(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("generation attempted a network connection")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    html = build_html()
    assert html == (ROOT / "docs/lab/index.html").read_text(encoding="utf-8")
    # No remote resource attributes, navigation, frames or forms. The CSP also
    # prohibits all resource loads except inline script and inline style.
    class OfflineParser(HTMLParser):
        def handle_starttag(self, tag, attrs):
            assert tag not in {"iframe", "object", "embed", "link", "base", "form"}
            for key, _ in attrs:
                assert key not in {"src", "srcset", "href", "action", "poster"}

    OfflineParser().feed(html)
    assert "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'none'" in html
    for forbidden_js in ("innerHTML", "outerHTML", "insertAdjacentHTML", "fetch(", "XMLHttpRequest", "WebSocket"):
        assert forbidden_js not in html


def test_sample_exports_match_teaching_case():
    for name, content in sample_csvs().items():
        assert content == (ROOT / "docs/audit-sample" / name).read_text(encoding="utf-8")
