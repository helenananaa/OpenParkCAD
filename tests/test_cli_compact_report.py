from __future__ import annotations

from dataclasses import replace
import hashlib
import inspect
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from openparkcad import cli, delivery_manifest, road_traversal
from tests.test_cli_and_exporters import _solve_args, _validated_stub, _write_site


def _layout():
    layout = _validated_stub()
    return replace(
        layout,
        site=replace(layout.site, name='JSON \"quoted\" \\ 中文 🙂'),
        selected_branches=[{
            "native_values": [None, True, False, 0, -0.0, 1e-300, 1e20],
            "text": 'comma, braces{} [] colon: tab\t newline\n quote\" backslash\\',
            "empty": [[], {}, ()],
        }],
    )


def _stub_drawings(monkeypatch):
    def dxf(_layout, path, **_options):
        Path(path).write_bytes(b"dxf output")

    def svg(_layout, path):
        Path(path).write_bytes(b"svg output")

    monkeypatch.setattr(cli, "write_dxf", dxf)
    monkeypatch.setattr(cli, "write_svg", svg)


def _freeze_preview_clock(monkeypatch):
    # An empty stored preview is rebuilt on every report, including its
    # not-requested road-validation duration. Compare every field with the
    # same clock rather than dropping runtime evidence from either payload.
    monkeypatch.setattr(road_traversal, "time", SimpleNamespace(perf_counter=lambda: 123.0))


def test_default_report_bytes_and_complete_compact_payload(tmp_path, monkeypatch):
    _freeze_preview_clock(monkeypatch)
    layout = _layout()
    pretty = tmp_path / "pretty.json"
    compact = tmp_path / "compact.json"

    cli._write_report(layout, pretty)
    cli._write_compact_report(layout, compact)

    payload = json.loads(pretty.read_text(encoding="utf-8"))
    assert json.loads(compact.read_text(encoding="utf-8")) == payload
    expected = json.dumps(payload, indent=2, allow_nan=False).replace("\n", os.linesep).encode("utf-8")
    assert pretty.read_bytes() == expected
    assert "\n" not in compact.read_text(encoding="utf-8")
    assert len(compact.read_bytes()) < len(pretty.read_bytes())
    assert payload["site"] == layout.site.name
    assert payload["selected_branches"][0]["text"] == layout.selected_branches[0]["text"]
    assert payload["report_contract_version"] == "openparkcad-report-0.3"
    assert payload["candidate_layout_preview"]["validation"]["road_traversal_validation"]["elapsed_seconds"] == 0.0
    assert {"traffic_graph", "engineering_validation", "input_diagnostics", "road_traversal_validation",
            "candidate_snapshot", "layout_search"} <= payload.keys()
    assert list(inspect.signature(cli._write_report).parameters) == ["layout", "path"]


def test_default_output_set_still_calls_original_two_argument_writer(tmp_path, monkeypatch):
    _stub_drawings(monkeypatch)
    calls = []

    def report(layout, path):
        calls.append((layout, Path(path)))
        Path(path).write_bytes(b"custom report")

    def compact(_layout, _path):
        raise AssertionError("default output set selected compact writer")

    monkeypatch.setattr(cli, "_write_report", report)
    monkeypatch.setattr(cli, "_write_compact_report", compact)
    layout = _layout()
    target = tmp_path / "report.json"
    cli._write_output_set(layout, tmp_path / "layout.dxf", tmp_path / "layout.svg", target)
    assert len(calls) == 1 and calls[0][0] is layout
    assert calls[0][1] != target and calls[0][1].suffix == ".tmp"
    assert target.read_bytes() == b"custom report"


def test_compact_cli_report_manifest_hashes_actual_staged_bytes(tmp_path, monkeypatch):
    _freeze_preview_clock(monkeypatch)
    layout = _layout()
    _stub_drawings(monkeypatch)
    monkeypatch.setattr(cli, "generate_layout", lambda _site: layout)
    site = _write_site(tmp_path / "site.json")
    args, dxf, svg, report = _solve_args(site, tmp_path / "out")
    review = report.parent / "review.json"
    manifest = report.parent / "manifest.json"
    args.extend(["--compact-report", "--review-bundle", str(review), "--delivery-manifest", str(manifest)])
    pretty = tmp_path / "pretty.json"
    cli._write_report(layout, pretty)

    assert cli.main(args) == 0

    report_bytes = report.read_bytes()
    assert json.loads(report_bytes) == json.loads(pretty.read_bytes())
    assert b"\n" not in report_bytes and report_bytes != pretty.read_bytes()
    assert "\n" in review.read_text(encoding="utf-8")
    assert "\n" in manifest.read_text(encoding="utf-8")
    payload = json.loads(manifest.read_bytes())
    for name, path in (("dxf", dxf), ("svg", svg), ("report", report), ("review_bundle", review)):
        assert payload["output_hashes"][name]["path"] == str(path)
        assert payload["output_hashes"][name]["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert payload["input_digest"] == hashlib.sha256(site.read_bytes()).hexdigest()
    assert not list(report.parent.glob(".*.tmp"))
    assert not list(report.parent.glob(".*.bak"))


@pytest.mark.parametrize("writer", [cli._write_report, cli._write_compact_report])
@pytest.mark.parametrize("bad_kind", ["nan", "infinity", "negative_infinity", "object", "cycle"])
def test_report_encoding_failure_precedes_open_and_preserves_existing_file(tmp_path, monkeypatch, writer, bad_kind):
    values = {"nan": float("nan"), "infinity": float("inf"), "negative_infinity": float("-inf"),
              "object": object(), "cycle": []}
    values["cycle"].append(values["cycle"])
    layout = _layout()
    layout.operational_quality["serialization_probe"] = values[bad_kind]
    target = tmp_path / "report.json"
    target.write_bytes(b"existing report")
    opened = []

    def forbidden_open(path, *_args, **_kwargs):
        opened.append(path)
        raise PermissionError("opening must follow successful encoding")

    expected_error = TypeError if bad_kind == "object" else ValueError
    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", forbidden_open)
        with pytest.raises(expected_error):
            writer(layout, target)
    assert opened == []
    assert target.read_bytes() == b"existing report"


@pytest.mark.parametrize("writer", [cli._write_report, cli._write_compact_report])
def test_report_file_error_follows_complete_encoding(tmp_path, monkeypatch, writer):
    events = []
    original_dumps = json.dumps

    def dumps(payload, *args, **kwargs):
        encoded = original_dumps(payload, *args, **kwargs)
        if isinstance(payload, dict) and "report_contract_version" in payload:
            events.append("encoded")
        return encoded

    def forbidden_open(_path, *_args, **_kwargs):
        events.append("open")
        raise PermissionError("file denied after encoding")

    monkeypatch.setattr(cli.json, "dumps", dumps)
    monkeypatch.setattr(Path, "open", forbidden_open)
    with pytest.raises(PermissionError, match="file denied after encoding"):
        writer(_layout(), tmp_path / "report.json")
    assert events == ["encoded", "open"]


@pytest.mark.parametrize("failure", ["engineering", "score"])
def test_compact_cli_keeps_publication_gates(tmp_path, monkeypatch, failure):
    layout = _layout()
    if failure == "engineering":
        layout = replace(layout, engineering_validation={"valid": False, "errors": ["engineering gate rejected"]})
    else:
        layout = replace(layout, score={"total": float("nan")})
    monkeypatch.setattr(cli, "generate_layout", lambda _site: layout)

    def forbidden_writer(_layout, _path):
        raise AssertionError("rejected layout reached report writer")

    monkeypatch.setattr(cli, "_write_compact_report", forbidden_writer)
    site = _write_site(tmp_path / "site.json")
    args, dxf, svg, report = _solve_args(site, tmp_path / "out")
    args.append("--compact-report")
    assert cli.main(args) == 3
    assert not any(path.exists() for path in (dxf, svg, report))


@pytest.mark.parametrize("failure", ["report_encode", "report_write", "manifest_build", "manifest_commit"])
def test_compact_output_set_failure_preserves_existing_files(tmp_path, monkeypatch, failure):
    _stub_drawings(monkeypatch)
    layout = _layout()
    dxf, svg, report, review, manifest = (tmp_path / name for name in (
        "layout.dxf", "layout.svg", "report.json", "review.json", "manifest.json",
    ))
    sentinels = {path: ("old " + path.name).encode("utf-8") for path in (dxf, svg, report, review, manifest)}
    for path, content in sentinels.items():
        path.write_bytes(content)

    if failure == "report_encode":
        layout.operational_quality["serialization_probe"] = float("nan")
    elif failure == "report_write":
        original_write = Path.write_text

        def fail_report_write(path, data, *args, **kwargs):
            if path.name.startswith(".report.json.") and path.suffix == ".tmp":
                original_write(path, "partial report", *args, **kwargs)
                raise OSError("compact report write failed")
            return original_write(path, data, *args, **kwargs)

        monkeypatch.setattr(Path, "write_text", fail_report_write)
    elif failure == "manifest_build":
        def fail_manifest(*_args, **kwargs):
            staged_report = kwargs["hash_from"]["report"]
            assert b"\n" not in staged_report.read_bytes()
            assert json.loads(staged_report.read_bytes())["report_contract_version"] == "openparkcad-report-0.3"
            assert report.read_bytes() == sentinels[report]
            raise OSError("compact manifest build failed")

        monkeypatch.setattr(delivery_manifest, "build_delivery_manifest", fail_manifest)
    else:
        original_replace = cli.os.replace

        def fail_manifest_commit(source, destination):
            if Path(destination) == manifest and Path(source).suffix == ".tmp":
                raise OSError("compact manifest commit failed")
            return original_replace(source, destination)

        monkeypatch.setattr(cli.os, "replace", fail_manifest_commit)

    expected_error = ValueError if failure == "report_encode" else OSError
    with pytest.raises(expected_error):
        cli._write_output_set(layout, dxf, svg, report, review_bundle_path=review,
                              delivery_manifest_path=manifest, input_bytes=b"source input", compact_report=True)
    for path, content in sentinels.items():
        assert path.read_bytes() == content
    assert not list(tmp_path.glob(".*.tmp"))
    assert not list(tmp_path.glob(".*.bak"))
