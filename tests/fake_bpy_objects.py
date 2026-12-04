"""Extra in-memory datablocks for the curve/text/metaball/volume domains.

tests/fake_bpy.py models meshes and the object lifecycle, which is all the
older domains need.  This module layers the six non-mesh datablocks on top of
the same bpy.data singleton so tests/test_domains_curves.py can run the real
domain code in a plain unittest process.  The shared fake stays untouched.

The fakes are intentionally small: attributes the domains read/write, plus
enough bookkeeping (spline points, point arrays, curve offsets) to assert on.
They mirror Blender 5.3, not 4.x: SplinePoints/SplineBezierPoints have no
remove(), PointCloud grows through resize(), and Curves grows through
add_curves().
"""

from __future__ import annotations

import os
import sys
import types

import fake_bpy

_MARKER = "_bkit_fake_objects_installed"

# ------------------------------------------------------------------- curves


class FakeBezierPoint:
    def __init__(self):
        self.co = [0.0, 0.0, 0.0]
        self.handle_left = [0.0, 0.0, 0.0]
        self.handle_right = [0.0, 0.0, 0.0]
        self.handle_left_type = "FREE"
        self.handle_right_type = "FREE"
        self.radius = 1.0
        self.tilt = 0.0


class FakeSplinePoint:
    def __init__(self):
        self.co = [0.0, 0.0, 0.0, 1.0]
        self.radius = 1.0
        self.tilt = 0.0
        self.weight = 1.0
        self.weight_softbody = 1.0


class _PointCollection:
    point_class = FakeSplinePoint

    def __init__(self, count=0):
        self._items = [self.point_class() for _ in range(count)]

    def add(self, count):
        count = int(count)
        if count < 0:
            raise RuntimeError("count must not be negative")
        self._items.extend(self.point_class() for _ in range(count))

    def __len__(self):
        return len(self._items)

    def __getitem__(self, index):
        return self._items[index]

    def __iter__(self):
        return iter(self._items)


class FakeBezierPoints(_PointCollection):
    point_class = FakeBezierPoint


class FakeSplinePoints(_PointCollection):
    point_class = FakeSplinePoint


class FakeSpline:
    def __init__(self, type_):
        self.type = type_
        self.resolution_u = 12
        self.resolution_v = 12
        self.use_cyclic_u = False
        self.use_cyclic_v = False
        self.use_endpoint_u = False
        self.use_endpoint_v = False
        self.order_u = 4
        self.order_v = 4
        self.material_index = 0
        self.use_smooth = True
        self.hide = False
        self.tilt_interpolation = "LINEAR"
        self.radius_interpolation = "LINEAR"
        if type_ == "BEZIER":
            self.bezier_points = FakeBezierPoints(1)
            self.points = FakeSplinePoints(0)
        else:
            self.points = FakeSplinePoints(1)
            self.bezier_points = FakeBezierPoints(0)


class FakeSplines:
    def __init__(self):
        self._items = []

    def new(self, type_):
        if type_ not in ("BEZIER", "NURBS", "POLY"):
            raise TypeError("unknown spline type " + str(type_))
        spline = FakeSpline(type_)
        self._items.append(spline)
        return spline

    def remove(self, spline):
        if spline not in self._items:
            raise RuntimeError("spline is not in this curve")
        self._items.remove(spline)

    def __len__(self):
        return len(self._items)

    def __iter__(self):
        return iter(self._items)

    def __getitem__(self, index):
        return self._items[index]


class FakeCurveProfilePoint:
    def __init__(self, x=0.0, y=0.0):
        self.location = [float(x), float(y)]
        self.handle_type_1 = "AUTO"
        self.handle_type_2 = "AUTO"
        self.select = False


class FakeCurveProfilePoints:
    def __init__(self, points=()):
        self._items = [FakeCurveProfilePoint(x, y) for x, y in points]

    def add(self, x, y):
        if isinstance(x, bool) or isinstance(y, bool) or                 not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
            raise TypeError("CurveProfilePoints.add(x, y) takes two numbers")
        point = FakeCurveProfilePoint(x, y)
        self._items.append(point)
        return point

    def remove(self, point):
        self._items.remove(point)

    def __len__(self):
        return len(self._items)

    def __getitem__(self, index):
        return self._items[index]

    def __iter__(self):
        return iter(self._items)


class FakeCurveProfile:
    """The embedded CurveProfile behind Curve.bevel_profile (5.3)."""

    PRESETS = ("LINE", "SUPPORTS", "CORNICE", "CROWN", "STEPS")

    def __init__(self):
        self._preset = "LINE"
        self._points = FakeCurveProfilePoints([(1.0, 0.0), (0.0, 1.0)])
        self.use_clip = True
        self.use_sample_even_lengths = False
        self.use_sample_straight_edges = False

    @property
    def preset(self):
        return self._preset

    @preset.setter
    def preset(self, value):
        name = str(value).upper()
        if name not in self.PRESETS:
            raise TypeError(f"enum {value!r} not found in {self.PRESETS}")
        self._preset = name
        if name == "LINE":
            self._points = FakeCurveProfilePoints([(1.0, 0.0), (0.0, 1.0)])

    @property
    def points(self):
        return self._points

    def update(self):
        return None

    def initialize(self, totsegments):
        return None


class FakeCurve:
    """Curve and Font data-blocks share this class, as they do in Blender."""

    def __init__(self, name, type_="CURVE"):
        self.name = name
        self.type = type_
        self.users = 0
        self.splines = FakeSplines()
        self.dimensions = "3D"
        self.resolution_u = 12
        self.resolution_v = 12
        self.bevel_depth = 0.0
        self.bevel_resolution = 4
        self._bevel_mode = "ROUND"
        self._bevel_profile = None
        self.bevel_object = None
        self.taper_object = None
        self.extrude = 0.0
        self.offset = 0.0
        self.fill_mode = "FULL"
        self.use_fill_caps = False
        self.size = 1.0
        self.space_character = 1.0
        self.space_line = 1.0
        self.space_word = 1.0
        self.offset_x = 0.0
        self.offset_y = 0.0
        self.shear = 0.0
        self.body = ""
        self.align_x = "LEFT"
        self.align_y = "TOP_BASELINE"
        self.font = None
        self.materials = []
        self.shape_keys = None

    @property
    def bevel_mode(self):
        return self._bevel_mode

    @bevel_mode.setter
    def bevel_mode(self, value):
        name = str(value).upper()
        if name not in ("ROUND", "OBJECT", "PROFILE"):
            raise TypeError(f"enum {value!r} is not a bevel mode")
        self._bevel_mode = name
        if name == "PROFILE" and self._bevel_profile is None:
            self._bevel_profile = FakeCurveProfile()

    @property
    def bevel_profile(self):
        # Read-only in Blender; assigning it raises AttributeError there too.
        return self._bevel_profile

    def update_tag(self):
        return None

    @property
    def object_type(self):
        return "FONT" if self.type == "FONT" else "CURVE"


# ----------------------------------------------------------------- metaballs


class FakeMetaElement:
    def __init__(self, type_="BALL"):
        self.type = type_
        self.co = [0.0, 0.0, 0.0]
        self.rotation = [0.0, 0.0, 0.0]
        self.radius = 2.0
        self.stiffness = 2.0
        self.size_x = 1.0
        self.size_y = 1.0
        self.size_z = 1.0
        self.use_negative = False
        self.use_scale_stiffness = False


class FakeMetaElements:
    def __init__(self):
        self._items = []

    def new(self, type="BALL"):
        element = FakeMetaElement(type)
        self._items.append(element)
        return element

    def remove(self, element):
        self._items.remove(element)

    def clear(self):
        self._items = []

    def __len__(self):
        return len(self._items)

    def __getitem__(self, index):
        return self._items[index]

    def __iter__(self):
        return iter(self._items)


class FakeMetaBall:
    object_type = "META"

    def __init__(self, name):
        self.name = name
        self.users = 0
        self.elements = FakeMetaElements()
        self.resolution = 0.4
        self.render_resolution = 0.2
        self.threshold = 0.6
        self.update_method = "UPDATE_ALWAYS"
        self.materials = []


# ------------------------------------------------------------------- volumes


class FakeGrids:
    def __init__(self, names=()):
        self._items = [types.SimpleNamespace(name=name) for name in names]

    def __len__(self):
        return len(self._items)

    def __iter__(self):
        return iter(self._items)

    def __getitem__(self, index):
        return self._items[index]


class FakeVolume:
    object_type = "VOLUME"

    def __init__(self, name):
        self.name = name
        self.users = 0
        self.filepath = ""
        self.is_sequence = False
        self.frame_start = 0
        self.frame_duration = 0
        self.frame_offset = 0
        self.velocity_scale = 1.0
        self.grids = FakeGrids()
        self.materials = []


# ---------------------------------------------------------------- pointcloud


class _FloatData:
    """The .data of a FLOAT point attribute; only foreach_set is exercised."""

    def __init__(self, owner):
        self._owner = owner

    def __len__(self):
        return len(self._owner._radii)

    def __getitem__(self, index):
        return types.SimpleNamespace(value=self._owner._radii[index])

    def foreach_set(self, prop, values):
        if prop != "value":
            raise AttributeError(prop)
        values = [float(value) for value in values]
        if len(values) != len(self._owner._radii):
            raise RuntimeError("attribute size mismatch")
        self._owner._radii[:] = values

    def foreach_get(self, prop, out):
        if prop != "value":
            raise AttributeError(prop)
        out[:] = list(self._owner._radii)


class FakeAttributes:
    def __init__(self, owner):
        self._owner = owner
        self._items = {}

    def get(self, name, default=None):
        return self._items.get(name, default)

    def new(self, name, type_="FLOAT", domain="POINT"):
        if name in self._items:
            raise RuntimeError("attribute " + name + " already exists")
        item = types.SimpleNamespace(name=name, data_type=type_, domain=domain,
                                     data=_FloatData(self._owner))
        self._items[name] = item
        return item

    def _ensure_radius(self):
        if "radius" not in self._items:
            self.new("radius", "FLOAT", "POINT")

    def __len__(self):
        return len(self._items)

    def __iter__(self):
        return iter(self._items.values())

    def __getitem__(self, name):
        return self._items[name]

    def __contains__(self, name):
        return name in self._items


class FakePoint:
    def __init__(self, owner, index):
        self._owner = owner
        self._index = index

    @property
    def co(self):
        start = self._index * 3
        return list(self._owner._co[start:start + 3])

    @co.setter
    def co(self, value):
        values = [float(component) for component in value]
        if len(values) != 3:
            raise TypeError("co must have three components")
        start = self._index * 3
        self._owner._co[start:start + 3] = values

    @property
    def radius(self):
        return self._owner._radii[self._index]

    @radius.setter
    def radius(self, value):
        self._owner._radii[self._index] = float(value)
        self._owner.attributes._ensure_radius()

    @property
    def index(self):
        return self._index


class FakePoints:
    def __init__(self, owner):
        self._owner = owner

    def __len__(self):
        return len(self._owner._co) // 3

    def __getitem__(self, index):
        return FakePoint(self._owner, index)

    def __iter__(self):
        return (FakePoint(self._owner, index) for index in range(len(self)))

    def foreach_set(self, prop, values):
        if prop != "co":
            raise AttributeError(prop)
        values = [float(value) for value in values]
        if len(values) != len(self._owner._co):
            raise RuntimeError("co size mismatch")
        self._owner._co[:] = values

    def foreach_get(self, prop, out):
        if prop != "co":
            raise AttributeError(prop)
        out[:] = list(self._owner._co)


class FakePointCloud:
    object_type = "POINTCLOUD"

    def __init__(self, name):
        self.name = name
        self.users = 0
        self._co = []
        self._radii = []
        self.attributes = FakeAttributes(self)
        self.materials = []

    @property
    def points(self):
        return FakePoints(self)

    def resize(self, size):
        size = int(size)
        if size < 0:
            raise RuntimeError("negative point cloud size")
        current = len(self._co) // 3
        if size < current:
            self._co = self._co[:size * 3]
            self._radii = self._radii[:size]
        elif size > current:
            self._co.extend([0.0] * ((size - current) * 3))
            self._radii.extend([0.01] * (size - current))


# --------------------------------------------------------------- hair curves


class FakeCurvePoint:
    def __init__(self, owner, index):
        self._owner = owner
        self._index = index

    @property
    def position(self):
        start = self._index * 3
        return list(self._owner._positions[start:start + 3])

    @position.setter
    def position(self, value):
        values = [float(component) for component in value]
        if len(values) != 3:
            raise TypeError("position must have three components")
        start = self._index * 3
        self._owner._positions[start:start + 3] = values

    @property
    def radius(self):
        return self._owner._radii[self._index]

    @radius.setter
    def radius(self, value):
        self._owner._radii[self._index] = float(value)
        self._owner.attributes._ensure_radius()

    @property
    def index(self):
        return self._index


class FakeHairPoints:
    def __init__(self, owner):
        self._owner = owner

    def __len__(self):
        return len(self._owner._positions) // 3

    def __getitem__(self, index):
        return FakeCurvePoint(self._owner, index)

    def __iter__(self):
        return (FakeCurvePoint(self._owner, index) for index in range(len(self)))

    def foreach_set(self, prop, values):
        if prop != "position":
            raise AttributeError(prop)
        values = [float(value) for value in values]
        if len(values) != len(self._owner._positions):
            raise RuntimeError("position size mismatch")
        self._owner._positions[:] = values

    def foreach_get(self, prop, out):
        if prop != "position":
            raise AttributeError(prop)
        out[:] = list(self._owner._positions)


class FakeHairSegments:
    def __init__(self, owner):
        self._owner = owner

    def __len__(self):
        return len(self._owner._segments)

    def __getitem__(self, index):
        return self._owner._segments[index]

    def __iter__(self):
        return iter(self._owner._segments)


class FakeHairCurves:
    object_type = "CURVES"

    def __init__(self, name):
        self.name = name
        self.users = 0
        self._positions = []
        self._radii = []
        self._segments = []
        self.attributes = FakeAttributes(self)
        self.materials = []

    @property
    def points(self):
        return FakeHairPoints(self)

    @property
    def position_data(self):
        return FakeHairPoints(self)

    @property
    def curves(self):
        return FakeHairSegments(self)

    def add_curves(self, sizes):
        for size in sizes:
            size = int(size)
            if size < 1:
                raise RuntimeError("curve needs at least one point")
            start = len(self._positions) // 3
            self._positions.extend([0.0] * (size * 3))
            self._radii.extend([0.005] * size)
            self._segments.append(types.SimpleNamespace(
                first_point_index=start, points_length=size,
                index=len(self._segments)))

    def remove_curves(self, indices):
        drop = sorted(set(int(index) for index in indices), reverse=True)
        for index in drop:
            segment = self._segments.pop(index)
            start = segment.first_point_index * 3
            end = start + segment.points_length * 3
            del self._positions[start:end]
            del self._radii[segment.first_point_index:
                            segment.first_point_index + segment.points_length]


# ------------------------------------------------------------------- fonts


class FakeVectorFont:
    def __init__(self, name):
        self.name = name
        self.filepath = ""
        self.users = 0


class FakeFontList(fake_bpy.FakeNamedList):
    def __init__(self):
        super().__init__(FakeVectorFont)

    def load(self, filepath, check_existing=False):
        path = os.path.abspath(filepath)
        if not os.path.isfile(path):
            raise RuntimeError("Error: Cannot read '" + path + "': No such file or directory")
        if check_existing:
            for item in self._items:
                if item.filepath == path:
                    return item
        item = self.new(os.path.splitext(os.path.basename(path))[0])
        item.filepath = path
        return item


# ------------------------------------------------------------------ install


def _object_type(data):
    return getattr(data, "object_type", "MESH")


_ORIGINAL_INIT = fake_bpy.FakeObject.__init__


def _object_init(self, name, data=None):
    _ORIGINAL_INIT(self, name, data)
    if data is not None and hasattr(data, "object_type"):
        self.type = _object_type(data)


def _evaluated_get(self, depsgraph=None):
    return self


def _update_tag(self, update_data=True):
    return None


_ORIGINAL_NEW_FROM_OBJECT = getattr(fake_bpy.FakeMeshList, "new_from_object", None)


def _new_from_object(self, obj, preserve_all_data_layers=False, depsgraph=None):
    """Fake of bpy.data.meshes.new_from_object for the objects we fake."""
    mesh = fake_bpy.FakeMesh(obj.name)
    type_ = getattr(obj, "type", "?")
    if type_ == "MESH" and _ORIGINAL_NEW_FROM_OBJECT is not None:
        # Meshes are modelled by fake_bpy itself (evaluated modifier stack).
        return _ORIGINAL_NEW_FROM_OBJECT(self, obj, preserve_all_data_layers, depsgraph)
    if type_ == "GREASEPENCIL" and _ORIGINAL_NEW_FROM_OBJECT is not None:
        # grease_pencil.to_mesh already has a fake in fake_bpy; keep it.
        return _ORIGINAL_NEW_FROM_OBJECT(self, obj, preserve_all_data_layers, depsgraph)
    if type_ == "FONT":
        mesh.from_pydata([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0),
                          (1.0, 1.0, 0.0), (0.0, 1.0, 0.0)], [], [[0, 1, 2, 3]])
    elif type_ == "CURVE":
        data = obj.data
        surface = (getattr(data, "bevel_depth", 0.0) > 0.0
                   or getattr(data, "extrude", 0.0) != 0.0
                   or getattr(data, "dimensions", "3D") == "2D")
        if surface:
            mesh.from_pydata([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0),
                              (1.0, 1.0, 0.0), (0.0, 1.0, 0.0)], [], [[0, 1, 2, 3]])
        else:
            mesh.from_pydata([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)], [], [])
    elif type_ == "META":
        if len(obj.data.elements):
            corners = [(-1.0, -1.0, -1.0), (1.0, -1.0, -1.0), (1.0, 1.0, -1.0),
                       (-1.0, 1.0, -1.0), (-1.0, -1.0, 1.0), (1.0, -1.0, 1.0),
                       (1.0, 1.0, 1.0), (-1.0, 1.0, 1.0)]
            mesh.from_pydata(corners, [], [[0, 1, 2, 3], [4, 7, 6, 5],
                                           [0, 4, 5, 1], [1, 5, 6, 2],
                                           [2, 6, 7, 3], [3, 7, 4, 0]])
        else:
            mesh.from_pydata([], [], [])
    else:
        raise RuntimeError("Error: Object does not have geometry data")
    self._items.append(mesh)
    return mesh


def _volume_import(filepath=None, directory="", files=None, **kwargs):
    if not filepath or not os.path.isfile(filepath):
        return {"CANCELLED"}
    path = os.path.abspath(filepath)
    volume = fake_bpy._DATA.volumes.new(os.path.splitext(os.path.basename(path))[0])
    volume.filepath = path
    volume.grids = FakeGrids(["density", "temperature"])
    obj = fake_bpy._DATA.objects.new(volume.name, volume)
    fake_bpy._DATA.scenes[0].collection.objects.link(obj)
    return {"FINISHED"}


def _patch_nodes():
    original_inputs = fake_bpy._node_inputs
    original_outputs = fake_bpy._node_outputs
    original_name = fake_bpy._node_name

    def node_inputs(type_):
        if type_ in ("ShaderNodePrincipledVolume", "ShaderNodeVolumePrincipled",
                     "PRINCIPLED_VOLUME"):
            return {"Density": fake_bpy.FakeSocket("Density", 1.0),
                    "Color": fake_bpy.FakeSocket("Color", [1.0, 1.0, 1.0, 1.0]),
                    "Anisotropy": fake_bpy.FakeSocket("Anisotropy", 0.0)}
        return original_inputs(type_)

    def node_outputs(type_):
        if type_ in ("ShaderNodePrincipledVolume", "ShaderNodeVolumePrincipled",
                     "PRINCIPLED_VOLUME"):
            return {"Volume": fake_bpy.FakeSocket("Volume")}
        return original_outputs(type_)

    def node_name(type_):
        if type_ in ("ShaderNodePrincipledVolume", "ShaderNodeVolumePrincipled",
                     "PRINCIPLED_VOLUME"):
            return "Principled Volume"
        return original_name(type_)

    fake_bpy._node_inputs = node_inputs
    fake_bpy._node_outputs = node_outputs
    fake_bpy._node_name = node_name
    fake_bpy._NODE_RNA_TYPE["ShaderNodePrincipledVolume"] = "PRINCIPLED_VOLUME"
    fake_bpy._NODE_RNA_TYPE["ShaderNodeVolumePrincipled"] = "PRINCIPLED_VOLUME"


def install():
    """Attach the extra data-blocks and patches to the installed fake bpy."""
    bpy = fake_bpy.install()
    if _MARKER in sys.modules:
        return bpy
    sys.modules[_MARKER] = bpy

    fake_bpy.FakeObject.__init__ = _object_init
    fake_bpy.FakeObject.evaluated_get = _evaluated_get
    fake_bpy.FakeObject.update_tag = _update_tag

    data = fake_bpy._DATA
    data.curves = fake_bpy.FakeNamedList(FakeCurve)
    data.metaballs = fake_bpy.FakeNamedList(FakeMetaBall)
    data.volumes = fake_bpy.FakeNamedList(FakeVolume)
    data.pointclouds = fake_bpy.FakeNamedList(FakePointCloud)
    data.hair_curves = fake_bpy.FakeNamedList(FakeHairCurves)
    data.fonts = FakeFontList()

    fake_bpy.FakeMeshList.new_from_object = _new_from_object

    depsgraph = types.SimpleNamespace(update=lambda: None)
    bpy.context.evaluated_depsgraph_get = lambda: depsgraph

    if not hasattr(bpy.ops, "object"):
        bpy.ops.object = types.SimpleNamespace()
    bpy.ops.object.volume_import = fake_bpy.FakeOperator(
        "volume_import",
        ("filepath", "directory", "files", "check_existing", "relative_path",
         "use_sequence_detection"),
        _volume_import,
    )

    _patch_nodes()
    return bpy


def reset():
    """Drop every datablock this module owns; call after fake_bpy.reset_scene()."""
    data = fake_bpy._DATA
    for name in ("curves", "metaballs", "volumes", "pointclouds",
                 "hair_curves", "fonts"):
        collection = getattr(data, name, None)
        if collection is None:
            continue
        for item in list(collection):
            collection.remove(item)
