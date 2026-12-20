"""Add-on preferences: port, token and the escape-hatch switch."""

from __future__ import annotations

import bpy

from bkit.protocol import DEFAULT_PORT


class BKIT_AddonPreferences(bpy.types.AddonPreferences):
    bl_idname = __package__

    port: bpy.props.IntProperty(
        name="Port",
        description="Loopback port for the command bridge",
        default=DEFAULT_PORT,
        min=1024,
        max=65535,
    )
    token: bpy.props.StringProperty(
        name="Token",
        description="Optional shared secret; empty accepts any local client",
        default="",
        subtype="PASSWORD",
    )
    allow_exec: bpy.props.BoolProperty(
        name="Allow code execution",
        description="Enable bkit_exec, the escape hatch for cases the typed tools cannot cover",
        default=False,
    )


CLASSES = (BKIT_AddonPreferences,)
