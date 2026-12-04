"""In-memory lattice data-blocks for tests/test_curve_lattice.py.

Blender 5.3 lattices have three resolution values, three interpolation enums
and control points with co (grid position, read-only) and co_deform (writable)
but no radius.  The fake mirrors that, including the reset of every control
point when a resolution value changes.
"""

from __future__ import annotations

import sys

import fake_bpy

_MARKER = "_bkit_fake_lattice_installed"

INTERPOLATION_TYPES = ("KEY_LINEAR", "KEY_CARDINAL", "KEY_CATMULL_ROM", "KEY_BSPLINE")
MAX_RESOLUTION = 64


class FakeLatticePoint:
    def __init__(self, lattice, u, v, w):
        self._lattice = lattice
        self._u = u
        self._v = v
        self._w = w
        self.select = False
        self.weight_softbody = 1.0
        self._co_deform = None

    @property
    def co(self):
        lattice = self._lattice
        return [lattice._axis(self._u, lattice.points_u),
                lattice._axis(self._v, lattice.points_v),
                lattice._axis(self._w, lattice.points_w)]

    @property
    def co_deform(self):
        return list(self._co_deform)

    @co_deform.setter
    def co_deform(self, value):
        values = [float(component) for component in value]
        if len(values) != 3:
            raise TypeError("co_deform needs three components")
        self._co_deform = values

    @property
    def groups(self):
        return []


class FakeLatticePoints:
    def __init__(self, lattice):
        self._lattice = lattice

    def __len__(self):
        return len(self._lattice._points)

    def __getitem__(self, index):
        return self._lattice._points[index]

    def __iter__(self):
        return iter(self._lattice._points)


class FakeLattice:
    object_type = "LATTICE"

    def __init__(self, name):
        self.name = name
        self.users = 0
        self.vertex_group = ""
        self.use_outside = False
        self._u = 2
        self._v = 2
        self._w = 2
        self._interpolation_u = "KEY_BSPLINE"
        self._interpolation_v = "KEY_BSPLINE"
        self._interpolation_w = "KEY_BSPLINE"
        self._points = []
        self._reset()

    @staticmethod
    def _axis(index, count):
        return float(index) - (count - 1) / 2.0

    def _reset(self):
        self._points = [FakeLatticePoint(self, u, v, w)
                        for w in range(self._w)
                        for v in range(self._v)
                        for u in range(self._u)]
        for point in self._points:
            point._co_deform = point.co

    def _set_resolution(self, axis, value):
        number = int(value)
        if number < 1:
            raise TypeError("lattice resolution must be at least 1")
        number = min(number, MAX_RESOLUTION)
        if number != getattr(self, "_" + axis):
            setattr(self, "_" + axis, number)
            self._reset()

    @property
    def points_u(self):
        return self._u

    @points_u.setter
    def points_u(self, value):
        self._set_resolution("u", value)

    @property
    def points_v(self):
        return self._v

    @points_v.setter
    def points_v(self, value):
        self._set_resolution("v", value)

    @property
    def points_w(self):
        return self._w

    @points_w.setter
    def points_w(self, value):
        self._set_resolution("w", value)

    @property
    def points(self):
        return FakeLatticePoints(self)

    def _interpolation(self, axis):
        return getattr(self, "_interpolation_" + axis)

    def _set_interpolation(self, axis, value):
        name = str(value).upper()
        if name not in INTERPOLATION_TYPES:
            raise TypeError(f"enum {value!r} not found in {INTERPOLATION_TYPES}")
        setattr(self, "_interpolation_" + axis, name)

    @property
    def interpolation_type_u(self):
        return self._interpolation_u

    @interpolation_type_u.setter
    def interpolation_type_u(self, value):
        self._set_interpolation("u", value)

    @property
    def interpolation_type_v(self):
        return self._interpolation_v

    @interpolation_type_v.setter
    def interpolation_type_v(self, value):
        self._set_interpolation("v", value)

    @property
    def interpolation_type_w(self):
        return self._interpolation_w

    @interpolation_type_w.setter
    def interpolation_type_w(self, value):
        self._set_interpolation("w", value)


_ORIGINAL_INIT = fake_bpy.FakeObject.__init__


def _object_init(self, name, data=None):
    _ORIGINAL_INIT(self, name, data)
    if data is not None and hasattr(data, "object_type"):
        self.type = data.object_type


def _update_tag(self, update_data=True):
    return None


def install():
    bpy = fake_bpy.install()
    if _MARKER in sys.modules:
        return bpy
    sys.modules[_MARKER] = bpy
    fake_bpy.FakeObject.__init__ = _object_init
    if not hasattr(fake_bpy.FakeObject, "update_tag"):
        fake_bpy.FakeObject.update_tag = _update_tag
    fake_bpy._DATA.lattices = fake_bpy.FakeNamedList(FakeLattice)
    return bpy


def reset():
    data = fake_bpy._DATA
    collection = getattr(data, "lattices", None)
    if collection is None:
        return
    for item in list(collection):
        collection.remove(item)
