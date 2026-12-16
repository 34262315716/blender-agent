"""Blender 5.3 check: mesh.knife cuts segments only (open + closed irregular quads); mesh.scale is edit-mode scaling."""

import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'addon'))
from bkit import commands  # noqa: E402


def edit(target, domain, verb, props=None):
    return commands.cmd_edit({'target': target, 'domain': domain, 'verb': verb, 'props': props or {}})


def query(what, name, props=None):
    return commands.cmd_query({'target': 'object', 'what': what, 'name': name, 'props': props or {}})


def make_plane(name):
    commands.cmd_focus({'finish': True})
    edit(name, 'object', 'create', {'verts': [[-2, -2, 0], [2, -2, 0], [2, 2, 0], [-2, 2, 0]],
                                     'faces': [[0, 1, 2, 3]]})


def face_count(name):
    return query('faces', name)['total']


# 1. open polyline with a bend cuts only its segments (2 faces, not 3)
make_plane('KOpen')
r = edit('KOpen', 'mesh', 'knife', {'face': 0, 'points': [[-2, -1, 0], [0, 0.5, 0], [2, -1, 0]]})
assert face_count('KOpen') == 2, r
print('KNIFE_BEND_OK', flush=True)

# 2. closed irregular quad loops: inner quads appear
make_plane('KLoop')
r = edit('KLoop', 'mesh', 'knife', {'face': 0, 'lines': [
    [[-1.5, -1.5, 0], [-0.6, -1.2, 0], [-0.4, -0.2, 0], [-1.6, -0.5, 0], [-1.5, -1.5, 0]],
    [[0.4, 0.2, 0], [1.6, 0.1, 0], [1.7, 1.5, 0], [0.5, 1.3, 0], [0.4, 0.2, 0]],
]})
geom = query('faces', 'KLoop', {'geometry': True})['faces']
quads = [f for f in geom if len(f['vertices']) == 4]
assert len(quads) >= 2, r
assert face_count('KLoop') > 2, r
print('KNIFE_QUADS_OK', flush=True)

# 3. open zigzag lines divide a plane into several pieces
make_plane('KDivide')
r = edit('KDivide', 'mesh', 'knife', {'face': 0, 'lines': [
    [[-2, -0.6, 0], [-0.5, -0.1, 0], [0.4, -0.8, 0], [2, -0.5, 0]],
    [[-2, 0.8, 0], [-0.3, 0.4, 0], [0.6, 1.1, 0], [2, 0.9, 0]],
    [[-0.6, -2, 0], [-0.2, -0.5, 0], [-0.4, 0.5, 0], [-0.1, 2, 0]],
]})
assert face_count('KDivide') >= 6, r
print('KNIFE_DIVIDE_OK', flush=True)

# 4. mesh.scale scales vertices (edit-mode S) without touching obj.scale
commands.cmd_focus({'finish': True})
edit('ScaleBox', 'object', 'create', {'verts': [[-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1],
                                              [-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1]],
                                     'faces': [[0, 1, 2, 3], [4, 7, 6, 5], [0, 4, 5, 1],
                                               [1, 5, 6, 2], [2, 6, 7, 3], [3, 7, 4, 0]]})
box = bpy.data.objects.get('ScaleBox')
bpy.context.view_layer.objects.active = box
box.select_set(True)
edit('ScaleBox', 'meshx', 'mode', {'mode': 'EDIT'})
edit('ScaleBox', 'mesh', 'select', {'verts': [4, 5, 6, 7], 'mode': 'SET'})
r = edit('ScaleBox', 'mesh', 'scale', {'scale': [2, 2, 2]})
assert r['moved'] == 4, r
edit('ScaleBox', 'meshx', 'mode', {'mode': 'OBJECT'})
assert list(box.scale) == [1.0, 1.0, 1.0], list(box.scale)
assert abs(box.data.vertices[4].co.x - (-2.0)) < 1e-4, box.data.vertices[4].co
print('MESH_SCALE_OK', flush=True)
print('KNIFE_SCALE_OK', flush=True)
