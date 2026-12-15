"""In-memory extensions for the uv / texture / shading domains.

tests/fake_bpy.py models only the slice the original domains touch. These
tests need UV layers, legacy textures, images, an object-mode switch and a
few node types, so this module installs those pieces *after*
fake_bpy.install(). fake_bpy.py itself is left untouched so parallel branches
can change it without colliding with feat/bkit-shading.
"""

from __future__ import annotations

import os
import struct
import types

import fake_bpy

# The wrappers below chain to these; install() rebinds the module names.
_ORIGINAL_NODE_NAME = fake_bpy._node_name
_ORIGINAL_NODE_INPUTS = fake_bpy._node_inputs
_ORIGINAL_NODE_OUTPUTS = fake_bpy._node_outputs

INSTALLED = False

TEXTURE_TYPES = ("IMAGE", "NOISE", "VORONOI", "CLOUDS", "MUSGRAVE", "MAGIC",
                 "STUCCI", "WOOD", "BLEND", "DISTORTED_NOISE", "MARBLE", "NONE")


# ------------------------------------------------------------------ uv layers


class FakeUVLoop:
    def __init__(self, uv=(0.0, 0.0)):
        self._uv = (float(uv[0]), float(uv[1]))

    @property
    def uv(self):
        return self._uv

    @uv.setter
    def uv(self, value):
        self._uv = (float(value[0]), float(value[1]))


class FakeUVLayer:
    def __init__(self, name, count=0):
        self.name = name
        self.active_render = False
        self.data = [FakeUVLoop() for _ in range(count)]

    def resize(self, count):
        while len(self.data) < count:
            self.data.append(FakeUVLoop())
        del self.data[count:]


class FakeUVLayers(list):
    def __init__(self, mesh):
        super().__init__()
        self.mesh = mesh
        self._active_index = -1

    def new(self, name="UVMap", **kwargs):
        layer = FakeUVLayer(name, len(getattr(self.mesh, "loops", [])))
        self.append(layer)
        self._active_index = len(self) - 1
        return layer

    def get(self, name, default=None):
        for layer in self:
            if layer.name == name:
                return layer
        return default

    @property
    def active_index(self):
        return self._active_index

    @active_index.setter
    def active_index(self, value):
        value = int(value)
        if value < 0 or value >= len(self):
            raise IndexError("active_index out of range")
        self._active_index = value

    @property
    def active(self):
        if 0 <= self._active_index < len(self):
            return self[self._active_index]
        return None


class FakeLoop:
    def __init__(self, vertex_index):
        self.vertex_index = vertex_index


# -------------------------------------------------------- textures and images


class FakeTexture:
    def __init__(self, name, type_="NONE"):
        self.name = name
        self.type = type_
        self.image = None
        self.noise_scale = 0.25
        self.intensity = 1.0


class FakeTextureList(fake_bpy.FakeNamedList):
    def __init__(self):
        super().__init__(FakeTexture)

    def new(self, name, type="NONE"):
        if type not in TEXTURE_TYPES:
            raise TypeError(
                "BlendDataTextures.new(): error with keyword argument type - "
                "enum " + repr(type) + " not found in " + repr(TEXTURE_TYPES))
        texture = FakeTexture(name, type)
        self._items.append(texture)
        return texture


class FakeImage:
    def __init__(self, name, width=0, height=0, source="GENERATED"):
        self.name = name
        self.size = [int(width), int(height)]
        self.channels = 4
        self.source = source
        self.filepath = ""
        self.packed_file = None
        self.file_format = "PNG"
        self.colorspace_settings = types.SimpleNamespace(name="sRGB")

    def pack(self):
        self.packed_file = object()

    def unpack(self, method="WRITE_LOCAL"):
        self.packed_file = None
        self.filepath = "//textures/" + self.name + ".png"


def _png_size(path):
    try:
        with open(path, "rb") as stream:
            header = stream.read(33)
        if header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
            return 0, 0
        width, height = struct.unpack(">II", header[16:24])
        return int(width), int(height)
    except OSError:
        return 0, 0


class FakeImageList(fake_bpy.FakeNamedList):
    def __init__(self):
        super().__init__(FakeImage)

    def load(self, filepath, check_existing=True):
        absolute = os.path.abspath(filepath)
        if check_existing:
            for image in self._items:
                if os.path.abspath(getattr(image, "filepath", "") or "") == absolute:
                    return image
        base = os.path.splitext(os.path.basename(absolute))[0]
        name = base
        index = 1
        while self.get(name) is not None:
            name = base + "." + f"{index:03d}"
            index += 1
        width, height = _png_size(absolute)
        image = FakeImage(name, width, height, "FILE")
        image.filepath = absolute
        self._items.append(image)
        return image


# ------------------------------------------------------------ material slots


class FakeMaterialSlot:
    def __init__(self, materials, index):
        self._materials = materials
        self._index = index

    @property
    def material(self):
        if self._index < len(self._materials):
            return self._materials[self._index]
        return None

    @material.setter
    def material(self, value):
        while len(self._materials) <= self._index:
            self._materials.append(None)
        self._materials[self._index] = value


class FakeMaterialSlots:
    """Derive slots from mesh.materials, like Blender does."""

    def __init__(self, obj):
        self.obj = obj

    def _materials(self):
        data = self.obj.data
        materials = getattr(data, "materials", None) if data is not None else None
        return materials if materials is not None else []

    def __len__(self):
        return len(self._materials())

    def __getitem__(self, index):
        materials = self._materials()
        if index < 0:
            index += len(materials)
        if index < 0 or index >= len(materials):
            raise IndexError(index)
        return FakeMaterialSlot(materials, index)

    def __iter__(self):
        for index in range(len(self)):
            yield self[index]


# ---------------------------------------------------------------- node types


def _node_name(type_):
    return {
        "ShaderNodeTexImage": "图像纹理",
        "ShaderNodeNormalMap": "法线贴图",
    }.get(type_) or _ORIGINAL_NODE_NAME(type_)


def _node_inputs(type_):
    if type_ == "ShaderNodeTexImage":
        return {"Vector": fake_bpy.FakeSocket("Vector"),
                "Color": fake_bpy.FakeSocket("Color", [0, 0, 0, 1]),
                "Alpha": fake_bpy.FakeSocket("Alpha", 1.0)}
    if type_ == "ShaderNodeNormalMap":
        return {"Strength": fake_bpy.FakeSocket("Strength", 1.0),
                "Color": fake_bpy.FakeSocket("Color", [0, 0, 0, 1])}
    inputs = dict(_ORIGINAL_NODE_INPUTS(type_))
    if type_ in ("BSDF_PRINCIPLED", "ShaderNodeBsdfPrincipled"):
        # fake_bpy models four sockets; shading tests also need these ones.
        inputs.setdefault("IOR", fake_bpy.FakeSocket("IOR", 1.45))
        inputs.setdefault("Normal", fake_bpy.FakeSocket("Normal"))
        inputs.setdefault("Emission Color",
                          fake_bpy.FakeSocket("Emission Color", [0, 0, 0, 1]))
        inputs.setdefault("Emission Strength", fake_bpy.FakeSocket("Emission Strength", 1.0))
        inputs.setdefault("Transmission Weight", fake_bpy.FakeSocket("Transmission Weight", 0.0))
        inputs.setdefault("Subsurface Weight", fake_bpy.FakeSocket("Subsurface Weight", 0.0))
        inputs.setdefault("Specular IOR Level", fake_bpy.FakeSocket("Specular IOR Level", 0.5))
        inputs.setdefault("Coat Weight", fake_bpy.FakeSocket("Coat Weight", 0.0))
        inputs.setdefault("Sheen Weight", fake_bpy.FakeSocket("Sheen Weight", 0.0))
    return inputs


def _node_outputs(type_):
    if type_ == "ShaderNodeTexImage":
        return {"Color": fake_bpy.FakeSocket("Color"),
                "Alpha": fake_bpy.FakeSocket("Alpha")}
    if type_ == "ShaderNodeNormalMap":
        return {"Normal": fake_bpy.FakeSocket("Normal")}
    return _ORIGINAL_NODE_OUTPUTS(type_)


def _links_remove(self, link):
    if link in self._items:
        self._items.remove(link)
    socket = getattr(link, "to_socket", None)
    source = getattr(link, "from_socket", None)
    if socket is not None and source in getattr(socket, "links", []):
        socket.links.remove(source)


# --------------------------------------------------------------- edit state


class FakeViewLayerObjects:
    def __init__(self, context):
        self.context = context
        self.active = None

    def _scene_objects(self):
        scene = self.context.scene
        return list(scene.objects) if scene is not None else []

    def __iter__(self):
        return iter(self._scene_objects())

    def __len__(self):
        return len(self._scene_objects())


def _mode_set(mode="OBJECT"):
    context = bpy.context
    objects = context.view_layer.objects
    if mode == "OBJECT":
        context.mode = "OBJECT"
        return {"FINISHED"}
    if mode != "EDIT":
        raise RuntimeError("unsupported fake edit mode " + repr(mode))
    active = objects.active
    if active is None:
        raise RuntimeError("no active object")
    if not active.select_get():
        raise RuntimeError("active object is not selected")
    context.mode = "EDIT_" + active.type
    return {"FINISHED"}


def _mesh_select_all(action="SELECT"):
    active = bpy.context.view_layer.objects.active
    if active is None or active.data is None:
        raise RuntimeError("no active mesh")
    if action == "DESELECT":
        value = False
    elif action == "INVERT":
        for collection in (active.data.vertices, active.data.edges, active.data.polygons):
            for item in collection:
                item.select = not bool(getattr(item, "select", False))
        return {"FINISHED"}
    else:
        value = True
    for collection in (active.data.vertices, active.data.edges, active.data.polygons):
        for item in collection:
            item.select = value
    return {"FINISHED"}


def _uv_handler(kind):
    def handler(**kwargs):
        active = bpy.context.view_layer.objects.active
        if active is None or active.data is None:
            raise RuntimeError("no active object")
        layer = active.data.uv_layers.active
        if layer is None:
            raise RuntimeError("no active UV layer")
        for index, item in enumerate(layer.data):
            item.uv = ((index % 7) / 10.0, (kind % 3) / 4.0)
        return {"FINISHED"}
    return handler


# ------------------------------------------------------------------- install


def install():
    global INSTALLED
    if INSTALLED:
        return
    fake_bpy.install()

    global bpy
    import bpy  # noqa: F401 - installed by fake_bpy

    data = bpy.data
    data.textures = FakeTextureList()
    data.images = FakeImageList()

    original_mesh_init = fake_bpy.FakeMesh.__init__
    original_from_pydata = fake_bpy.FakeMesh.from_pydata

    def mesh_init(self, name):
        original_mesh_init(self, name)
        self.loops = []
        self.loop_total = 0
        self.uv_layers = FakeUVLayers(self)
        self.materials = []

    def from_pydata(self, verts, edges, faces):
        original_from_pydata(self, verts, edges, faces)
        loops = []
        for polygon in self.polygons:
            polygon.loop_indices = list(range(len(loops), len(loops) + len(polygon.vertices)))
            for vertex_index in polygon.vertices:
                loops.append(FakeLoop(vertex_index))
        self.loops = loops
        self.loop_total = len(loops)
        for layer in self.uv_layers:
            layer.resize(len(loops))

    fake_bpy.FakeMesh.__init__ = mesh_init
    fake_bpy.FakeMesh.from_pydata = from_pydata

    fake_bpy.FakeVertex.select = False
    fake_bpy.FakeEdge.select = False
    fake_bpy.FakeEdge.use_seam = False
    fake_bpy.FakePolygon.select = False

    original_object_init = fake_bpy.FakeObject.__init__

    def object_init(self, name, data=None):
        original_object_init(self, name, data)
        self._selected = False
        self.material_slots = FakeMaterialSlots(self)

    def select_get(self):
        return bool(getattr(self, "_selected", False))

    def select_set(self, value):
        self._selected = bool(value)

    fake_bpy.FakeObject.__init__ = object_init
    fake_bpy.FakeObject.select_get = select_get
    fake_bpy.FakeObject.select_set = select_set

    context = bpy.context
    context.mode = "OBJECT"
    # Keep the shared view-layer table: other fake extensions (rig, geometry)
    # put membership semantics on it, and replacing it here loses them.
    view_layer = context.view_layer
    objects = getattr(view_layer, "objects", None)
    if objects is None:
        setattr(view_layer, "objects", fake_bpy.FakeViewLayerObjects(context.scene))

    ops = bpy.ops
    # Merge into ops.object: rig/physics installs parent_set, forcefield_toggle
    # and a richer mode_set here, and a wholesale replacement would drop them.
    object_ops = getattr(ops, "object", None)
    if object_ops is None:
        object_ops = types.SimpleNamespace()
        ops.object = object_ops
    if not hasattr(object_ops, "mode_set"):
        object_ops.mode_set = fake_bpy.FakeOperator("mode_set", ("mode",), _mode_set)
    ops.mesh = types.SimpleNamespace(
        select_all=fake_bpy.FakeOperator("select_all", ("action",), _mesh_select_all),
        customdata_custom_splitnormals_clear=fake_bpy.FakeOperator(
            "customdata_custom_splitnormals_clear", (), lambda **kwargs: {"FINISHED"}))
    ops.uv = types.SimpleNamespace(
        smart_project=fake_bpy.FakeOperator(
            "smart_project", ("angle_limit", "island_margin", "correct_aspect"),
            _uv_handler(1)),
        unwrap=fake_bpy.FakeOperator("unwrap", ("method", "margin"), _uv_handler(2)),
        cube_project=fake_bpy.FakeOperator(
            "cube_project", ("cube_size", "correct_aspect"), _uv_handler(3)),
        cylinder_project=fake_bpy.FakeOperator(
            "cylinder_project", ("correct_aspect",), _uv_handler(4)),
        sphere_project=fake_bpy.FakeOperator(
            "sphere_project", ("correct_aspect",), _uv_handler(5)),
        lightmap_pack=fake_bpy.FakeOperator(
            "lightmap_pack", ("PREF_CONTEXT", "PREF_MARGIN_DIV"), _uv_handler(6)),
        pack_islands=fake_bpy.FakeOperator(
            "pack_islands", ("rotate", "margin"), _uv_handler(7)),
    )

    fake_bpy._NODE_RNA_TYPE["ShaderNodeTexImage"] = "TEX_IMAGE"
    fake_bpy._NODE_RNA_TYPE["ShaderNodeNormalMap"] = "NORMAL_MAP"
    fake_bpy._node_name = _node_name
    fake_bpy._node_inputs = _node_inputs
    fake_bpy._node_outputs = _node_outputs
    fake_bpy.FakeNode.image = None
    fake_bpy.FakeLinks.remove = _links_remove

    INSTALLED = True


def reset():
    """Drop textures/images and put the edit state back between tests."""
    data = bpy.data
    for texture in list(data.textures):
        data.textures.remove(texture)
    for image in list(data.images):
        data.images.remove(image)
    context = bpy.context
    context.mode = "OBJECT"
    context.view_layer.objects.active = None
    for obj in context.scene.objects:
        obj.select_set(False)
