"""Findings a developer has decided about: stable keys, `.codemind/ignore.yml`, and what hides."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codemind.analysis import find_issues
from codemind.analysis.ignore import (
    IgnoreFileError,
    add_ignored,
    ignore_command,
    load_ignored,
    members_key,
    read_ignored,
    remove_ignored,
    shell_quote,
)
from codemind.analysis.refactor import find_refactorings
from codemind.cli import app
from codemind.core.graph import CodeGraph, GraphEdge, GraphNode
from codemind.graph.store import GraphStore

MISSING = "unmatched_call:w.S:/api/orders/{*}/archive"


def _graph(call_line: int = 7, reverse: bool = False) -> CodeGraph:
    """One warning (a call to a missing route), one info (an uncalled controller), one cycle."""
    g = CodeGraph.empty("p")
    nodes = [
        GraphNode(id="c.Orders", name="Orders", type="controller", language="java", package="c",
                  file="api/Orders.java", metadata={
                      "routes": ["/api/orders"],
                      "route_details": [{"path": "/api/orders", "method": "GET", "line": 3}]}),
        GraphNode(id="c.Spare", name="Spare", type="controller", language="java", package="c",
                  file="api/Spare.java", metadata={
                      "routes": ["/api/spare"],
                      "route_details": [{"path": "/api/spare", "method": "GET", "line": 3}]}),
        GraphNode(id="w.S", name="S", type="service", language="typescript", package="", file="web/S.ts",
                  metadata={"api_calls": ["/api/orders", "/api/orders/{*}/archive"], "call_details": [
                      {"path": "/api/orders", "method": "GET", "line": 2, "code": "url"},
                      {"path": "/api/orders/{*}/archive", "method": "POST", "line": call_line, "code": "url"}]}),
        GraphNode(id="x.A", name="A", type="service", language="java", package="x", file="A.java",
                  annotations=["Service"]),
        GraphNode(id="x.B", name="B", type="service", language="java", package="x", file="B.java",
                  annotations=["Service"]),
    ]
    for n in (reversed(nodes) if reverse else nodes):
        g.add_node(n)
    edges = [GraphEdge("w.S", "c.Orders", "cross_layer"), GraphEdge("x.A", "x.B", "injects"),
             GraphEdge("x.B", "x.A", "injects")]
    for e in (reversed(edges) if reverse else edges):
        g.add_edge(e)
    return g


def _project(tmp_path: Path, graph: CodeGraph | None = None) -> Path:
    root = tmp_path / "My Project"
    (root / ".codemind").mkdir(parents=True)
    (root / ".codemind" / "config.yml").write_text("project:\n  name: p\n", encoding="utf-8")
    GraphStore().save(graph or _graph(), root / ".codemind")
    return root


def _run(*args: str):
    return CliRunner().invoke(app, list(args))


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


# ── keys ─────────────────────────────────────────────────────────────────────


def test_every_finding_has_its_own_key() -> None:
    g = _graph()
    keys = [f.key for f in [*find_issues(g), *find_refactorings(g)]]
    assert all(keys) and len(keys) == len(set(keys))
    assert MISSING in keys and "uncalled_controller:c.Spare" in keys
    assert "dependency_cycle:x.A+x.B" in keys and "break_cycle:x.A+x.B" in keys


def test_keys_do_not_change_when_lines_or_order_do() -> None:
    before = {f.key for f in [*find_issues(_graph()), *find_refactorings(_graph())]}
    moved = _graph(call_line=91, reverse=True)
    assert {f.key for f in [*find_issues(moved), *find_refactorings(moved)]} == before
    assert not any(re.search(r":\d+$", k) for k in before)       # no line numbers in a key


def test_a_cycle_is_named_by_its_members_not_by_where_it_starts() -> None:
    assert members_key(["b", "a", "c"]) == members_key(["c", "b", "a"]) == "a+b+c"
    big = members_key([f"n{i}" for i in range(9)])
    assert big == members_key([f"n{i}" for i in reversed(range(9))]) and big.startswith("n0+8more-")


def test_refactoring_keys_cover_every_kind() -> None:
    g = CodeGraph.empty("p")
    g.add_node(GraphNode(id="x.S", name="S", type="service", language="java", package="x", file="S.java",
                         metadata={"dependency_use": {"unused": ["Zed", "Audit"]}}))
    [r] = find_refactorings(g)
    assert r.key == "unused_dependency:x.S:Audit,Zed"            # sorted, so the order found does not matter


# ── the file ─────────────────────────────────────────────────────────────────


def test_file_round_trip_is_readable_yaml(tmp_path: Path) -> None:
    add_ignored(tmp_path, [MISSING], "planned for the next release", today="2026-12-01")
    add_ignored(tmp_path, ["uncalled_controller:c.Spare"], today="2026-12-02")
    text = (tmp_path / "ignore.yml").read_text(encoding="utf-8")
    assert text.startswith("#") and "reason: planned for the next release" in text
    assert text.index("uncalled_controller") < text.index("unmatched_call")   # sorted by key
    entries = load_ignored(tmp_path)
    assert entries[MISSING].reason == "planned for the next release" and entries[MISSING].date == "2026-12-01"
    assert entries["uncalled_controller:c.Spare"].reason == ""
    add_ignored(tmp_path, [MISSING], "", today="2026-12-09")       # again: keeps the reason and the date
    assert load_ignored(tmp_path)[MISSING].date == "2026-12-01"
    assert load_ignored(tmp_path)[MISSING].reason == "planned for the next release"
    assert remove_ignored(tmp_path, [MISSING, "nope"]) == [MISSING]
    assert list(load_ignored(tmp_path)) == ["uncalled_controller:c.Spare"]


def test_a_hand_written_file_is_accepted(tmp_path: Path) -> None:
    (tmp_path / "ignore.yml").write_text(
        "ignored:\n  - uncalled_controller:c.Spare\n  - key: 'a:b'\n    date: 2026-12-01\n", encoding="utf-8")
    entries = load_ignored(tmp_path)
    assert set(entries) == {"uncalled_controller:c.Spare", "a:b"} and entries["a:b"].date == "2026-12-01"


@pytest.mark.parametrize("text", ["ignored: [", "ignored: yes\n", "- just\n- a list\n", "ignored:\n  - reason: x\n"])
def test_a_broken_file_is_an_error_not_an_empty_list(tmp_path: Path, text: str) -> None:
    (tmp_path / "ignore.yml").write_text(text, encoding="utf-8")
    with pytest.raises(IgnoreFileError):
        load_ignored(tmp_path)
    entries, error = read_ignored(tmp_path)
    assert entries == {} and "ignore.yml" in error


def test_no_file_and_an_empty_file_mean_nothing_is_ignored(tmp_path: Path) -> None:
    assert load_ignored(tmp_path) == {}
    (tmp_path / "ignore.yml").write_text("# nothing yet\n", encoding="utf-8")
    assert load_ignored(tmp_path) == {}


def test_the_copied_command_survives_a_shell() -> None:
    assert shell_quote(MISSING) == f'"{MISSING}"'                 # {*} needs quotes in zsh
    assert shell_quote("a:$.B") == "'a:$.B'"                      # $ would expand inside double quotes
    assert shell_quote("it's:`x`") == "'it'\\''s:`x`'"
    assert ignore_command("issues", MISSING) == f'codemind issues --ignore "{MISSING}"'
    assert ignore_command("refactor", "split_class:x.S", undo=True) == 'codemind refactor --unignore "split_class:x.S"'


# ── the commands ─────────────────────────────────────────────────────────────


def test_issues_prints_keys_and_hides_what_is_ignored(tmp_path: Path) -> None:
    root = _project(tmp_path)
    first = _flat(_run("issues", "--path", str(root)).stdout)
    assert f"key: {MISSING}" in first
    done = _run("issues", "--path", str(root), "--ignore", MISSING, "--reason", "planned")
    assert done.exit_code == 0 and "Marked as known" in done.stdout
    assert load_ignored(root / ".codemind")[MISSING].reason == "planned"
    after = _flat(_run("issues", "--path", str(root)).stdout)
    assert MISSING not in after and "1 marked as known hidden; --all shows them" in after
    everything = _flat(_run("issues", "--path", str(root), "--all").stdout)
    assert f"key: {MISSING}" in everything and "(ignored: planned" in everything
    back = _run("issues", "--path", str(root), "--unignore", MISSING)
    assert back.exit_code == 0 and "Shown again" in back.stdout
    assert f"key: {MISSING}" in _flat(_run("issues", "--path", str(root)).stdout)


def test_an_unknown_key_is_refused(tmp_path: Path) -> None:
    root = _project(tmp_path)
    result = _run("issues", "--path", str(root), "--ignore", "unmatched_call:w.S:/typo")
    assert result.exit_code == 1 and "No finding has the key" in result.stdout
    assert not (root / ".codemind" / "ignore.yml").exists()


def test_json_carries_the_flag_and_the_key(tmp_path: Path) -> None:
    root = _project(tmp_path)
    _run("issues", "--path", str(root), "--ignore", MISSING, "--reason", "planned")
    data = json.loads(_run("issues", "--json", "--path", str(root)).stdout)
    by_key = {i["key"]: i for i in data["issues"]}
    assert by_key[MISSING]["ignored"] is True and by_key[MISSING]["ignore_reason"] == "planned"
    assert by_key["uncalled_controller:c.Spare"]["ignored"] is False
    assert data["ignored_count"] == 1 and {"kind", "severity", "title", "fix", "locations"} <= set(by_key[MISSING])


def test_fail_on_is_for_ci(tmp_path: Path) -> None:
    root = _project(tmp_path)
    assert _run("issues", "--path", str(root)).exit_code == 0                      # without it, never fails
    failing = _run("issues", "--path", str(root), "--fail-on", "warning")
    assert failing.exit_code == 1 and "not marked as known" in _flat(failing.stdout)
    assert _run("issues", "--path", str(root), "--fail-on", "error").exit_code == 0   # nothing that serious
    as_json = _run("issues", "--json", "--path", str(root), "--fail-on", "warning")
    assert as_json.exit_code == 1 and json.loads(as_json.stdout)["failed"] is True
    _run("issues", "--path", str(root), "--ignore", MISSING, "--ignore", "dependency_cycle:x.A+x.B")
    assert _run("issues", "--path", str(root), "--fail-on", "warning").exit_code == 0
    assert _run("issues", "--path", str(root), "--fail-on", "info").exit_code == 1    # the uncalled controller
    assert _run("issues", "--path", str(root), "--fail-on", "sometimes").exit_code == 2


def test_a_broken_file_hides_nothing_and_says_so(tmp_path: Path) -> None:
    root = _project(tmp_path)
    (root / ".codemind" / "ignore.yml").write_text("ignored: [", encoding="utf-8")
    shown = _run("issues", "--path", str(root), "--fail-on", "warning")
    assert shown.exit_code == 1 and "Nothing is hidden until the file is fixed" in _flat(shown.stdout)
    assert "ignore_file_error" in json.loads(_run("issues", "--json", "--path", str(root)).stdout)
    refused = _run("issues", "--path", str(root), "--ignore", MISSING)
    assert refused.exit_code == 1 and "nothing was changed" in _flat(refused.stdout)
    assert (root / ".codemind" / "ignore.yml").read_text(encoding="utf-8") == "ignored: ["


def test_entries_that_match_nothing_any_more_are_pointed_out(tmp_path: Path) -> None:
    root = _project(tmp_path)
    add_ignored(root / ".codemind", ["unmatched_call:w.Gone:/api/old"])
    text = _flat(_run("issues", "--path", str(root)).stdout)
    assert "1 entry in .codemind/ignore.yml no longer match" in text and "unmatched_call:w.Gone:/api/old" in text


def test_refactor_hides_shows_and_reports(tmp_path: Path) -> None:
    root = _project(tmp_path)
    key = "break_cycle:x.A+x.B"
    assert f"key: {key}" in _flat(_run("refactor", "--path", str(root)).stdout)
    assert _run("refactor", "--path", str(root), "--ignore", key, "--reason", "accepted").exit_code == 0
    after = _flat(_run("refactor", "--path", str(root)).stdout)
    assert key not in after and "marked as known" in after
    assert "(ignored: accepted" in _flat(_run("refactor", "--path", str(root), "--all").stdout)
    data = json.loads(_run("refactor", "--json", "--path", str(root)).stdout)
    assert data["ignored_count"] == 1 and data["refactorings"][0]["ignored"] is True
    assert "rescan_needed" in data                                    # existing fields stay


# ── the tool and the page ────────────────────────────────────────────────────


def test_the_tool_leaves_ignored_findings_out_and_says_how_many(tmp_path: Path) -> None:
    from codemind.mcp.tools import tool_find_issues

    g = _graph()
    before = tool_find_issues(g, codemind_dir=tmp_path)
    add_ignored(tmp_path, [MISSING, "break_cycle:x.A+x.B"])
    after = tool_find_issues(g, codemind_dir=tmp_path)
    assert after.data["total"] == before.data["total"] - 1 and after.data["ignored"] == 1
    assert MISSING not in [i["key"] for i in after.data["issues"]]
    assert "1 more are marked as known" in str(after)
    plan = tool_find_issues(g, refactor=True, codemind_dir=tmp_path)
    assert plan.data["ignored"] == 1 and plan.data["total"] == 0
    assert tool_find_issues(g).data["total"] == before.data["total"]   # no folder given: nothing hidden


def test_the_page_gets_ignored_findings_marked_with_the_command_to_copy(tmp_path: Path) -> None:
    from codemind.viewer import build_view_data, render_html

    g = _graph()
    add_ignored(tmp_path, [MISSING], "planned", today="2026-12-01")
    data = build_view_data(g, codemind_dir=tmp_path)
    by_key = {i["key"]: i for i in data["issues"]}
    assert by_key[MISSING]["ignored"] and by_key[MISSING]["ignore_reason"] == "planned"
    assert by_key[MISSING]["ignore_command"] == f'codemind issues --unignore "{MISSING}"'
    other = by_key["uncalled_controller:c.Spare"]
    assert not other["ignored"] and other["ignore_command"] == 'codemind issues --ignore "uncalled_controller:c.Spare"'
    [ref] = data["refactorings"]
    assert ref["ignore_command"] == 'codemind refactor --ignore "break_cycle:x.A+x.B"'
    assert data["ignore_file_error"] == ""
    html = render_html(data)
    assert "Copy command to mark as known" in html and "showKnown" in html
    (tmp_path / "ignore.yml").write_text("ignored: [", encoding="utf-8")
    broken = build_view_data(g, codemind_dir=tmp_path)
    assert broken["ignore_file_error"] and not any(i["ignored"] for i in broken["issues"])
