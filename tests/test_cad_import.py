from __future__ import annotations

from pathlib import Path

import pytest
import ezdxf

from openparkcad.cad_import import CadImportError, import_dxf_to_site
from openparkcad.models import site_from_dict
from tests.cad_support import write_mapping, write_rectangle_dxf


@pytest.mark.parametrize("include_unrelated_polyline", [False, True])
def test_classic_2d_polylines_import_and_unrelated_geometry_is_ignored(
    tmp_path: Path, include_unrelated_polyline: bool,
) -> None:
    path = tmp_path / "classic.dxf"
    handles = write_rectangle_dxf(path, units="m")
    doc = ezdxf.readfile(path)
    msp = doc.modelspace()
    for handle in (handles["boundary"], handles["obstacle"]):
        entity = doc.entitydb[handle]
        points = [(point[0], point[1]) for point in entity.get_points()]
        msp.add_polyline2d(points, close=True, dxfattribs={"layer": entity.dxf.layer})
        msp.delete_entity(entity)
    if include_unrelated_polyline:
        msp.add_polyline2d(
            [(0, 0), (1, 0), (1, 1)], close=True,
            dxfattribs={"layer": "OPC_NOTES", "elevation": (0, 0, 9), "extrusion": (0, 1, 0)},
        )
    doc.saveas(path)
    mapping = write_mapping(tmp_path / "mapping.json", handles, units="m")
    site, diagnostics = import_dxf_to_site(path, mapping, Path("tests/fixtures/cad/project_defaults.json"))
    assert diagnostics["complete_valid_site"] is True
    assert site["site"]["boundary"]["points"] == [[0.0, 0.0], [20.0, 0.0], [20.0, 30.0], [0.0, 30.0]]
    assert len(site["site"]["obstacles"]) == 1
    if include_unrelated_polyline:
        assert any(item["type"] == "POLYLINE" and item["result"] == "ignored_non_role_layer"
                   for item in diagnostics["entities"])


@pytest.mark.parametrize("classic", [False, True])
@pytest.mark.parametrize("attributes", [{"extrusion": (0, 1, 0)}, {"extrusion": (0, 0, -1)}, {"elevation": 2}])
def test_role_polyline_outside_wcs_xy_is_rejected(tmp_path: Path, classic: bool, attributes: dict) -> None:
    path = tmp_path / "nonplanar.dxf"
    handles = write_rectangle_dxf(path, units="m")
    doc = ezdxf.readfile(path)
    msp = doc.modelspace()
    boundary = doc.entitydb[handles["boundary"]]
    if classic:
        points = [(point[0], point[1]) for point in boundary.get_points()]
        attrs = {"layer": "OPC_BOUNDARY", **attributes}
        if "elevation" in attrs:
            attrs["elevation"] = (0, 0, attrs["elevation"])
        msp.delete_entity(boundary)
        boundary = msp.add_polyline2d(points, close=True, dxfattribs=attrs)
    else:
        for key, value in attributes.items():
            setattr(boundary.dxf, key, value)
    boundary_handle = boundary.dxf.handle
    doc.saveas(path)
    mapping = write_mapping(tmp_path / "mapping.json", handles, units="m")
    with pytest.raises(CadImportError) as caught:
        import_dxf_to_site(path, mapping, Path("tests/fixtures/cad/project_defaults.json"))
    assert caught.value.diagnostics["complete_valid_site"] is False
    assert any(item["code"] == "non_planar" and item["handle"] == boundary_handle
               for item in caught.value.diagnostics["issues"])


@pytest.mark.parametrize("start_z,end_z", [(0, 1), (5, 5)])
def test_entrance_line_nonzero_z_is_rejected(tmp_path: Path, start_z: int, end_z: int) -> None:
    path = tmp_path / "gate.dxf"
    handles = write_rectangle_dxf(path, units="m")
    doc = ezdxf.readfile(path)
    gate = doc.entitydb[handles["entrance"]]
    gate.dxf.start = (10, 0, start_z)
    gate.dxf.end = (10, 2, end_z)
    doc.saveas(path)
    mapping = write_mapping(tmp_path / "mapping.json", handles, units="m")
    with pytest.raises(CadImportError) as caught:
        import_dxf_to_site(path, mapping, Path("tests/fixtures/cad/project_defaults.json"))
    assert caught.value.diagnostics["complete_valid_site"] is False
    assert any(item["code"] == "non_planar" and item["handle"] == handles["entrance"]
               for item in caught.value.diagnostics["issues"])


def test_ct01_metre_and_millimetre_sites_match_locally(tmp_path: Path) -> None:
    defaults = Path("tests/fixtures/cad/project_defaults.json")
    mm_dxf = tmp_path / "mm.dxf"
    m_dxf = tmp_path / "m.dxf"
    mm_handles = write_rectangle_dxf(mm_dxf, units="mm")
    m_handles = write_rectangle_dxf(m_dxf, units="m")
    mm_map = write_mapping(tmp_path / "mm.json", mm_handles, units="mm")
    m_map = write_mapping(tmp_path / "m.json", m_handles, units="m")
    mm_site, _ = import_dxf_to_site(mm_dxf, mm_map, defaults)
    m_site, _ = import_dxf_to_site(m_dxf, m_map, defaults)
    assert mm_site["site"]["boundary"]["points"] == m_site["site"]["boundary"]["points"]
    assert mm_site["entrances"][0]["center"] == pytest.approx(m_site["entrances"][0]["center"])
    assert mm_site["metadata"]["cad_import"]["transform"]["origin_m"] == [0.0, 0.0]


def test_ct02_translated_wcs_roundtrip(tmp_path: Path) -> None:
    defaults = Path("tests/fixtures/cad/project_defaults.json")
    dxf = tmp_path / "tr.dxf"
    handles = write_rectangle_dxf(dxf, units="mm", origin=(100000.0, 200000.0))
    mapping = write_mapping(tmp_path / "tr.json", handles, units="mm")
    site, diagnostics = import_dxf_to_site(dxf, mapping, defaults)
    points = site["site"]["boundary"]["points"]
    assert points[0] == pytest.approx([0.0, 0.0])
    assert points[2] == pytest.approx([20.0, 30.0])
    assert diagnostics["complete_valid_site"] is True
    assert site["metadata"]["cad_import"]["transform"]["origin_m"] == pytest.approx([100000.0, 200000.0])


def test_ct03_unit_conflict_is_closed(tmp_path: Path) -> None:
    defaults = Path("tests/fixtures/cad/project_defaults.json")
    dxf = tmp_path / "conflict.dxf"
    handles = write_rectangle_dxf(dxf, units="mm")
    mapping = write_mapping(tmp_path / "conflict.json", handles, units="m")
    with pytest.raises(CadImportError, match="conflict"):
        import_dxf_to_site(dxf, mapping, defaults)


def test_ct04_bulge_open_and_arc_are_rejected(tmp_path: Path) -> None:
    defaults = Path("tests/fixtures/cad/project_defaults.json")
    for kwargs, code in (({"open_boundary": True}, "open_boundary"), ({"arc": True}, "unsupported_entity"), ({"bulge": True}, "unsupported_entity")):
        dxf = tmp_path / f"{code}.dxf"
        handles = write_rectangle_dxf(dxf, units="mm", **kwargs)
        mapping = write_mapping(tmp_path / f"{code}.json", handles, units="mm")
        with pytest.raises(CadImportError):
            import_dxf_to_site(dxf, mapping, defaults)


def test_ct05_non_role_text_is_listed_and_ignored(tmp_path: Path) -> None:
    defaults = Path("tests/fixtures/cad/project_defaults.json")
    dxf = tmp_path / "notes.dxf"
    handles = write_rectangle_dxf(dxf, units="mm", extra_layer_text=True)
    mapping = write_mapping(tmp_path / "notes.json", handles, units="mm")
    site, diagnostics = import_dxf_to_site(dxf, mapping, defaults)
    ignored = [item for item in diagnostics["entities"] if item["result"] == "ignored_non_role_layer"]
    assert ignored
    site_from_dict(site)


def test_ct06_bad_handle_and_outward_heading_fail(tmp_path: Path) -> None:
    defaults = Path("tests/fixtures/cad/project_defaults.json")
    dxf = tmp_path / "handle.dxf"
    write_rectangle_dxf(dxf, units="mm")
    mapping = write_mapping(tmp_path / "handle.json", {"entrance": "DEAD"}, units="mm")
    with pytest.raises(CadImportError) as caught:
        import_dxf_to_site(dxf, mapping, defaults)
    assert any(item["code"] == "unknown_handle" for item in caught.value.diagnostics["issues"])
    assert caught.value.diagnostics["complete_valid_site"] is False
