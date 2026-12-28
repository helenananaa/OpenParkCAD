"""Custom corpora must be archived and checked for drift during workers."""
import importlib.util
import json
from pathlib import Path
import sys
import zipfile

import pytest


@pytest.fixture
def runner(tmp_path, monkeypatch):
    source = Path(__file__).resolve().parents[1] / "tools/benchmark_generation_quality.py"
    spec = importlib.util.spec_from_file_location("quality_runner", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    tool = tmp_path / "tools/benchmark_generation_quality.py"
    tool.parent.mkdir()
    tool.write_bytes(source.read_bytes())
    (tmp_path / "pyproject.toml").write_text("[project]\nname='fixture'\n")
    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(module, "__file__", str(tool))
    case = tmp_path / "custom/site.json"
    case.parent.mkdir()
    case.write_text("{}")
    manifest = case.parent / "manifest.json"
    manifest.write_text(json.dumps({"scope": "synthetic", "cases": [{
        "id": "site", "path": "custom/site.json", "sha256": module.digest(case.read_bytes()),
        "split": "development", "expectation": "characterize"}]}))
    return module, manifest, case


@pytest.mark.parametrize("changed", ["case", "manifest"])
def test_custom_corpus_drift_during_worker_is_rejected(runner, monkeypatch, tmp_path, changed):
    module, manifest, case = runner
    out = tmp_path / "result"
    monkeypatch.setattr(sys, "argv", ["benchmark", "--manifest", str(manifest), "--out", str(out)])

    def mutate(*args):
        path = case if changed == "case" else manifest
        path.write_text(path.read_text() + "\n")
        return {"outcome": "not_accepted", "accepted_stalls": 0}

    monkeypatch.setattr(module, "run_worker", mutate)
    with pytest.raises(RuntimeError, match="Source changed during worker execution"):
        module.main()
    with zipfile.ZipFile(out / "source.zip") as archive:
        assert archive.read("custom/site.json") == b"{}"
        assert "custom/manifest.json" in archive.namelist()
    assert not (out / "summary.json").exists()


def test_custom_corpus_is_recorded_and_archived(runner, monkeypatch, tmp_path):
    module, manifest, case = runner
    out = tmp_path / "result"
    monkeypatch.setattr(sys, "argv", ["benchmark", "--manifest", str(manifest), "--out", str(out)])
    monkeypatch.setattr(module, "run_worker", lambda *args: {"outcome": "not_accepted", "accepted_stalls": 0})
    module.main()
    plan = json.loads((out / "plan.json").read_text())
    assert plan["manifest"] == "custom/manifest.json"
    assert plan["source_hashes"]["custom/site.json"] == module.digest(case.read_bytes())
    assert json.loads((out / "summary.json").read_text())["cells"] == 1
