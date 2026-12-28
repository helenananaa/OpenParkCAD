"""Delivery hashes preserve staged output identity without whole-file allocation."""
import hashlib
from pathlib import Path
import tracemalloc

import pytest

from openparkcad.delivery_manifest import _sha256_file, build_delivery_manifest
from tests.test_cli_and_exporters import _validated_stub


@pytest.mark.parametrize("size", [0, 65535, 65536, 65537, 3 * 65536 + 17])
def test_delivery_hash_matches_sha256_across_file_boundaries(tmp_path: Path, size: int) -> None:
    content = (bytes(range(256)) * ((size + 255) // 256))[:size]
    path = tmp_path / "output.bin"
    path.write_bytes(content)
    assert _sha256_file(path) == hashlib.sha256(content).hexdigest()


def test_delivery_hash_has_bounded_peak_allocation(tmp_path: Path) -> None:
    path = tmp_path / "large-output.bin"
    chunk = bytes(range(256)) * 256
    expected = hashlib.sha256()
    with path.open("wb") as handle:
        for _ in range(64):
            handle.write(chunk)
            expected.update(chunk)
    tracemalloc.start()
    try:
        actual = _sha256_file(path)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert actual == expected.hexdigest()
    assert peak < 1024 * 1024, "Hashing a 4 MiB output must not allocate the whole file"


def test_manifest_hashes_staged_bytes_but_records_published_path(tmp_path: Path) -> None:
    target = tmp_path / "published.dxf"
    staged = tmp_path / "staged.dxf"
    target.write_bytes(b"previous delivery")
    staged.write_bytes(b"replacement delivery")
    manifest = build_delivery_manifest(
        _validated_stub(), output_paths={"dxf": target}, hash_from={"dxf": staged}
    )
    assert manifest["output_hashes"]["dxf"] == {
        "path": str(target), "sha256": hashlib.sha256(b"replacement delivery").hexdigest()
    }
    assert target.read_bytes() == b"previous delivery"


def test_delivery_hash_keeps_read_errors(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        _sha256_file(tmp_path / "missing.dxf")
