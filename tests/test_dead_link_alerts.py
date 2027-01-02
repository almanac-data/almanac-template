"""When `alert_on_dead_links.py` closes a dead-link issue, and what it claims when it does."""
import importlib.util
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _load():
    spec = importlib.util.spec_from_file_location("aodl", ROOT / "scripts/alert_on_dead_links.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeGitHub:
    def __init__(self, issues):
        self.issues = issues
        self.created = []
        self.closed = {}

    def open_automated_issues(self):
        return self.issues

    def ensure_labels(self):
        pass

    def create_issue(self, title, body, labels):
        self.created.append(title)

    def update_issue_body(self, number, body):
        pass

    def close_issue(self, number, comment):
        assert number not in self.closed, "issue closed twice"
        self.closed[number] = comment


def _row(id_="example", http=200, status="live"):
    """A report row, with the flags derived the way check_links.py derives them."""
    reachable = http is not None and http < 400
    blocked = http in {401, 403, 406, 429}
    flagged = status in ("live", "frozen") and not reachable and not blocked
    return {"id": id_, "url": f"https://host.example/{id_}", "declared_status": status,
            "http": http, "reachable": reachable, "blocked": blocked, "flagged": flagged,
            "note": ""}


def _reconcile(report, tracked=("example",), threshold=5):
    mod = _load()
    gh = FakeGitHub([{"number": n, "body": mod._marker("id", id_)}
                     for n, id_ in enumerate(tracked, 1)])
    mod.reconcile(report, gh, threshold)
    return gh


def test_recovered_source_closes_its_issue():
    gh = _reconcile([_row(http=200)])
    assert "Reachable again" in gh.closed[1]


@pytest.mark.parametrize("code", [401, 403, 406, 429])
def test_dead_source_that_becomes_blocked_closes_without_claiming_recovery(code):
    gh = _reconcile([_row(http=code)])
    assert f"blocks the probe (HTTP {code})" in gh.closed[1]
    assert "Reachable again" not in gh.closed[1]


@pytest.mark.parametrize("status", ["dark", "superseded"])
def test_reclassified_entry_closes_its_issue_while_still_down(status):
    gh = _reconcile([_row(http=None, status=status)])
    assert f"declared `{status}`" in gh.closed[1]


@pytest.mark.parametrize("code", [None, 404, 500, 503])
def test_source_that_is_still_dead_keeps_one_issue(code):
    gh = _reconcile([_row(http=code)])
    assert gh.closed == {}
    assert gh.created == []


def test_entry_missing_from_the_report_keeps_its_issue():
    gh = _reconcile([_row("other")])
    assert gh.closed == {}


def test_blocked_source_never_opens_an_issue():
    gh = _reconcile([_row(http=403)], tracked=())
    assert gh.created == []


def test_host_outage_supersedes_the_individual_issue():
    gh = _reconcile([_row("example", 503), _row("other", 503)], threshold=2)
    assert "Superseded by the host-level outage issue for `host.example`" in gh.closed[1]
    assert len(gh.created) == 1
