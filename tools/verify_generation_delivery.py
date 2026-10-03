"""Audit a metre-coordinate solve delivery; does not rerun feasibility or grant approval.

Run from the solve working directory, or supply --root for manifest-relative paths.
Source-coordinate exports are intentionally outside this verifier's scope.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET

import ezdxf
from shapely.geometry import Polygon


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_svg(path, review, geometry, identity):
    svg = ET.parse(path).getroot()
    ns = '{http://www.w3.org/2000/svg}'

    def points(element):
        return [tuple(map(float, pair.split(','))) for pair in element.attrib['points'].split()]

    boundary = svg.find(f'{ns}polygon')
    require(boundary is not None, 'SVG boundary missing')
    boundary_points = points(boundary)
    reference = review['site']['boundary']
    dx = boundary_points[0][0] - reference[0][0]
    dy = boundary_points[0][1] + reference[0][1]

    def transformed(coords):
        return [(x + dx, dy - y) for x, y in coords]

    # SVG rounds metres to three decimal places; two rounded endpoints can
    # contribute up to 0.001 m per axis to the inferred translation error.
    tolerance = .002
    require(Polygon(boundary_points).hausdorff_distance(Polygon(transformed(reference))) < tolerance,
            'SVG boundary transform mismatch')
    expected = {}
    for stall in geometry['stalls']:
        label = stall['id']
        if label.startswith('PL-STALL-'):
            label = 'P-' + label.removeprefix('PL-STALL-')
        require(label not in expected, 'ambiguous SVG stall labels')
        expected[label] = Polygon(transformed(stall['polygon']))
    found = set()
    for element in svg.findall(f'{ns}polygon'):
        label = element.get('data-stall-id')
        if label is None:
            continue
        require(label in expected and label not in found, 'SVG unexpected/duplicate stall')
        require(Polygon(points(element)).hausdorff_distance(expected[label]) < tolerance,
                f'SVG stall geometry mismatch {label}')
        found.add(label)
    require(found == set(expected), 'SVG missing official stalls')
    groups = [g for g in svg.findall(f'{ns}g') if g.get('id') == 'road-traversal']
    require(len(groups) == 1 and groups[0].get('data-layout-identity') == identity, 'SVG evidence identity mismatch')
    traces = {j['stall_id']: transformed(j['trajectory']) for j in review['journeys']}
    found_traces = set()
    for line in groups[0].findall(f'{ns}polyline'):
        label = line.get('data-stall-id')
        require(label in traces and label not in found_traces, 'SVG unexpected/duplicate trajectory')
        actual = points(line)
        require(len(actual) == len(traces[label]) and all(math.dist(a, b) < tolerance
                for a, b in zip(actual, traces[label])), 'SVG trajectory geometry mismatch')
        found_traces.add(label)
    require(found_traces == set(traces), 'SVG missing trajectories')
    return len(found)


def verify(input_path: Path, manifest_path: Path, root: Path):
    manifest = read_json(manifest_path)
    require(manifest['version'] == 'delivery-manifest-1', 'unsupported manifest')
    require(hashlib.sha256(input_path.read_bytes()).hexdigest() == manifest['input_digest'], 'input hash mismatch')
    paths = {}
    for kind in ('dxf', 'svg', 'report', 'review_bundle'):
        entry = manifest['output_hashes'][kind]
        paths[kind] = root / entry['path']
        require(hashlib.sha256(paths[kind].read_bytes()).hexdigest() == entry['sha256'], f'{kind} hash mismatch')
    report, review = read_json(paths['report']), read_json(paths['review_bundle'])
    official = manifest['official_layout']
    require(report['stall_count'] == official['stall_count'] == review['official']['stall_count'], 'stall counts differ')
    road = report['road_traversal_validation']
    require(road['status'] == 'passed' and road['stall_coverage'] == report['stall_count'], 'incomplete journey coverage')
    require(report['engineering_validation']['valid'] is True, 'engineering not valid')
    require(road['layout_identity'] == review['official']['layout_identity'], 'review evidence belongs to another layout')
    candidates = [c for c in review['candidates'] if c.get('official')]
    require(len(candidates) == 1, 'expected exactly one official review candidate')
    candidate = candidates[0]
    require(candidate['candidate_id'] == review['official']['candidate_id'], 'official candidate mismatch')
    geometry = candidate['geometry']
    encoded = json.dumps(geometry, sort_keys=True, separators=(',', ':')).encode('utf-8')
    require(hashlib.sha256(encoded).hexdigest() == official['geometry_digest'], 'geometry digest mismatch')
    expected = {}
    for kind, label in (('stalls', 'parking_stall'), ('aisles', 'parking_aisle')):
        ids = [item['id'] for item in geometry[kind]]
        require(len(ids) == len(set(ids)), f'duplicate {kind} IDs in review')
        require(set(ids) == set(official['stall_ids' if kind == 'stalls' else 'aisle_ids']), f'{kind} manifest IDs differ')
        expected.update({(label, item['id']): Polygon(item['polygon']) for item in geometry[kind]})
    document = ezdxf.readfile(paths['dxf'])
    require(document.units == ezdxf.units.M, 'only metre-coordinate exports are supported')
    review_traces = {j['stall_id']: j['trajectory'] for j in review['journeys']}
    found, trajectories = set(), set()
    for entity in document.modelspace().query('LWPOLYLINE'):
        if not entity.has_xdata('OPENPARKCAD'):
            continue
        values = [tag.value for tag in entity.get_xdata('OPENPARKCAD') if tag.code == 1000]
        if values[0] == 'road_traversal':
            require(values[2] == road['layout_identity'], 'DXF trajectory identity mismatch')
            points = list(entity.get_points('xy'))
            expected_trace = review_traces.get(values[1], [])
            require(values[1] not in trajectories, 'duplicate DXF trajectory')
            require(len(points) >= 2 and len(points) == len(expected_trace), 'DXF trajectory point count differs')
            require(all(math.dist(a, b) < 1e-7 for a, b in zip(points, expected_trace)),
                    'DXF trajectory differs from review')
            trajectories.add(values[1])
            continue
        key = tuple(values[:2])
        if values[0] not in ('parking_stall', 'parking_aisle'):
            continue
        require(key in expected and key not in found, f'unexpected/duplicate DXF object {key}')
        polygon = Polygon(entity.get_points('xy'))
        require(entity.closed, f'open DXF polygon {key}')
        require(polygon.hausdorff_distance(expected[key]) < 1e-7
                and polygon.symmetric_difference(expected[key]).area < 1e-6, f'DXF geometry mismatch {key}')
        found.add(key)
    require(found == set(expected), 'DXF missing official objects')
    require(trajectories == set(official['stall_ids']), 'DXF trajectories do not cover every stall')
    svg_stalls = verify_svg(paths['svg'], review, geometry, road['layout_identity'])
    require(manifest['human_review']['status'] == 'not_reviewed', 'unexpected human approval claim')
    return {'verified': True, 'scope': 'delivery_identity_dxf_and_svg_geometry_not_new_feasibility_validation',
            'stall_count': report['stall_count'], 'road_coverage': road['stall_coverage'],
            'dxf_objects': len(found), 'dxf_trajectory_stalls': len(trajectories),
            'svg_stalls': svg_stalls,
            'layout_identity': road['layout_identity'], 'human_review': 'not_reviewed'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--root', type=Path, default=Path.cwd())
    args = parser.parse_args()
    print(json.dumps(verify(args.input, args.manifest, args.root), indent=2))


if __name__ == '__main__':
    main()
