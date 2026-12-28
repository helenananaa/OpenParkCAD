"""A failed new benchmark worker must never inherit a previous green result."""
import json

import pytest

from openparkcad.layout_benchmark import benchmark_exit_code, run_benchmark
from tests.test_layout_benchmark import REPO_ROOT, TINY_VALID, _case, _mini_manifest


def test_reused_output_directory_cannot_reuse_old_success(tmp_path):
    manifest = _mini_manifest(tmp_path / "manifest.json", [
        _case("tiny", TINY_VALID, "valid_with_required_checks", ["graph", "maneuver", "site", "engineering"])
    ])
    args = dict(manifest_path=manifest, profile="legacy", subset="full", repeats=1,
                timeout_seconds=30, out_dir=tmp_path / "run", repo_root=REPO_ROOT,
                variant_filter=("legacy-greedy",))
    first = run_benchmark(**args)
    assert first["runs"][0]["outcome"] == "valid"
    worker = tmp_path / "failed.py"
    worker.write_text("raise SystemExit(99)\n", encoding="utf-8")
    failed = run_benchmark(**args, worker_script=worker)
    assert failed["runs"][0]["outcome"] == "exception"
    assert benchmark_exit_code(failed) != 0
    case_dir = tmp_path / "run/cases/tiny/legacy-greedy/1"
    payload = json.loads((case_dir / "result.json").read_text(encoding="utf-8"))
    assert not payload["expectation_met"]
    assert "worker exit 99" in payload["error"]
    old = list(case_dir.glob("previous-result-*.json"))
    assert len(old) == 1
    assert json.loads(old[0].read_text(encoding="utf-8"))["outcome"] == "valid"


def test_nonzero_worker_with_fresh_success_receipt_is_rejected(tmp_path):
    manifest = _mini_manifest(tmp_path / "manifest.json", [
        _case("tiny", TINY_VALID, "valid_with_required_checks", ["graph"])
    ])
    worker = tmp_path / "false_success.py"
    worker.write_text("import sys,json\nfrom pathlib import Path\n"
        "out=Path(sys.argv[sys.argv.index('--out-dir')+1])\n"
        "(out/'result.json').write_text(json.dumps({'outcome':'valid','expectation_met':True}))\n"
        "raise SystemExit(99)\n", encoding="utf-8")
    failed = run_benchmark(manifest_path=manifest, profile="legacy", subset="full", repeats=1,
        timeout_seconds=30, out_dir=tmp_path / "run", repo_root=REPO_ROOT,
        variant_filter=("legacy-greedy",), worker_script=worker)
    assert failed["runs"][0]["outcome"] == "exception"
    assert benchmark_exit_code(failed) != 0


@pytest.mark.parametrize("returncode", [0, 99])
@pytest.mark.parametrize("receipt", ["{", "[]", "null", "{}"])
def test_bad_new_worker_receipt_is_preserved_and_reported_as_exception(tmp_path, returncode, receipt):
    manifest = _mini_manifest(tmp_path / "manifest.json", [
        _case("tiny", TINY_VALID, "valid_with_required_checks", ["graph"])
    ])
    worker = tmp_path / "bad_receipt.py"
    worker.write_text(
        "import sys\nfrom pathlib import Path\n"
        "out=Path(sys.argv[sys.argv.index('--out-dir')+1])\n"
        f"(out/'result.json').write_text({receipt!r},encoding='utf-8')\n"
        f"raise SystemExit({returncode})\n", encoding="utf-8",
    )
    run_dir = tmp_path / "run"
    result = run_benchmark(
        manifest_path=manifest, profile="legacy", subset="full", repeats=1,
        timeout_seconds=30, out_dir=run_dir, repo_root=REPO_ROOT,
        variant_filter=("legacy-greedy",), worker_script=worker,
    )
    assert result["runs"][0]["outcome"] == "exception"
    assert benchmark_exit_code(result) != 0
    assert (run_dir / "run.json").is_file()
    assert (run_dir / "summary.csv").is_file()
    case_dir = run_dir / "cases/tiny/legacy-greedy/1"
    payload = json.loads((case_dir / "result.json").read_text(encoding="utf-8"))
    assert payload["outcome"] == "exception"
    assert payload["expectation_met"] is False
    assert f"worker exit {returncode}" in payload["error"]
    assert "invalid worker result.json" in payload["error"]
    assert payload["identity"]["source_input_mutated"] is False
    archived = list(case_dir.glob("failed-worker-result-*.json"))
    assert len(archived) == 1
    assert archived[0].read_text(encoding="utf-8") == receipt
