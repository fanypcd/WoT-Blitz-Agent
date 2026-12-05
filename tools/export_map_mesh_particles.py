"""Export the native stationary flow-mesh map particle class."""
from __future__ import annotations

import math

import numpy as np

from export_attachment_particles import _mesh_particle_geometry, _native_mesh_sampler, _stationary_mesh_entry
from export_map_ambient_sprites import _atlas, _finite, _soft_depth_slope
from export_tank_glb import Geometry


class MapMeshParticleExporter:
    def __init__(self, game_data, scg_path, glb):
        self.game_data = game_data
        self.scg_path = scg_path
        self.glb = glb
        self.entries = []
        self.geometry = None
        self.meshes = glb.meshes
        self.mesh_ids = {}
        self.atlases = {}
        self.samplers = glb.samplers
        self.textures = glb.textures

    @property
    def accessors(self):
        return self.glb.accessors

    def _view(self, data):
        return self.glb.add_view(data)

    def mesh(self, vertices, normals, uv, indices, _material):
        idx = self.glb.add_shared_mesh(None, vertices.tolist(), indices, uv[0].tolist(), normals.tolist(), None)
        self.glb.meshes[idx]["primitives"][0].pop("material")
        return idx

    def _channel(self, layer, field, sampler_field):
        source, sampler = layer.get(field), layer.get(sampler_field)
        if not isinstance(source, str):
            raise ValueError("Missing mesh atlas")
        key = (source, sampler)
        if key not in self.atlases:
            png, frames = _atlas(self.game_data, source)
            if len(frames) != 1 or frames[0][4:] != [0, 0, 1, 1]:
                raise ValueError("Unsupported trim on a mesh flow atlas")
            texture = self.glb.add_texture(("mapMeshParticle", *key), png, "image/png")
            self.atlases[key] = (_native_mesh_sampler(self, texture, sampler), frames[0][:4])
        return self.atlases[key]

    def add(self, layer, emitter, position, duration, delay, distances, variant):
        flags = ("enableFlowAnimation", "flowSpeedVariation", "flowOffsetVariation",
                 "flowSpeedOverLife", "flowOffsetOverLife", "enableNoise", "enableMask",
                 "inheritPosition", "inheritChangesRotation", "inheritChangesScale",
                 "isDisabled", "isLooped", "enableFog", "isSingle")
        if layer.get("enableFlow") is not True or any(layer.get(key) for key in flags):
            return
        values = [layer.get(key) for key in ("flowSpeed", "flowOffset")]
        life_variation = layer.get("lifeVariation") or 0
        active = layer.get("activeLODS")
        if (not all(_finite(value) for value in [*values, life_variation]) or life_variation < 0
                or not isinstance(active, list) or len(active) != 4 or not any(active)
                or any(type(value) is not bool for value in active)):
            return
        # For this explicit non-inherited mesh class, the native Z basis is
        # world aligned. Strip the handled material/lifetime flags only.
        row = _stationary_mesh_entry({
            **layer, "enableFlow": False, "lifeVariation": None, "softParticles": False,
            "inheritPosition": True, "inheritChangesRotation": True,
        }, emitter, np.eye(4), np.asarray(position), 1, duration, delay, allow_overlap=True)
        if row is None:
            return
        emission_span = min(row["life"] + life_variation, min(row["end"], duration) - row["start"])
        if not 0 < math.ceil(row["rate"] * emission_span) <= 64:
            return
        source_id = layer.get("meshGeometryId")
        if type(source_id) is not int:
            return
        try:
            slope = _soft_depth_slope(layer)
            texture, rect = self._channel(layer, "spritePath", "spriteSampler")
            flow_texture, flow_rect = self._channel(layer, "flowmapPath", "flowmapSampler")
        except (OSError, UnicodeError, ValueError):
            return
        if self.geometry is None:
            self.geometry = Geometry(self.scg_path)
        if source_id not in self.mesh_ids:
            # The shared SCG decoder uses the adapter above for glTF writes.
            self.mesh_ids[source_id] = _mesh_particle_geometry(self.geometry, self, source_id)
        mesh = self.mesh_ids[source_id]
        if mesh is None:
            return
        row.update({
            "mesh": mesh, "texture": texture, "rect": rect, "playOnce": False,
            "name": layer.get("name", ""), "lifeVariation": life_variation,
            "lod": {"distances": distances, "active": active},
            "flow": {"texture": flow_texture, "rect": flow_rect, "speed": values[0],
                     "strength": values[1], "uvScale": [1, 1], "uvSpeed": [0, 0]},
        })
        if slope is not None:
            row["softDepthSlope"] = slope
        if variant is not None:
            row["mdVariant"] = variant
        self.entries.append(row)
