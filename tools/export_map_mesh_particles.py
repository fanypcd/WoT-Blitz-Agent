"""Export native map mesh-particle classes into scene GLB extras."""
from __future__ import annotations

import math

import numpy as np

from export_attachment_particles import (
    _flow_mesh_entry,
    _mesh_particle_entry,
    _mesh_particle_geometry,
    _native_mesh_sampler,
    _stationary_mesh_entry,
)
from export_map_ambient_sprites import _atlas, _finite, _soft_depth_slope
from export_tank_glb import Geometry


def _transform_matrix(transform):
    translation = transform.get("translation") or [0.0, 0.0, 0.0]
    x, y, z, w = transform.get("rotation") or [0.0, 0.0, 0.0, 1.0]
    length = math.sqrt(x * x + y * y + z * z + w * w)
    if not math.isfinite(length) or length <= 0:
        raise ValueError("Invalid entity rotation")
    x, y, z, w = (value / length for value in (x, y, z, w))
    matrix = np.eye(4)
    matrix[:3, :3] = np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])
    matrix[:3, 3] = translation
    return matrix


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

    def mesh(self, vertices, normals, uv, indices, _material, **kwargs):
        idx = self.glb.add_shared_mesh(None, vertices.tolist(), indices, uv[0].tolist(),
                                      normals.tolist(), None, **kwargs)
        self.glb.meshes[idx]["primitives"][0].pop("material")
        return idx

    def _texture(self, layer, field, sampler_field):
        source, sampler = layer.get(field), layer.get(sampler_field)
        if not isinstance(source, str):
            raise ValueError("Missing mesh atlas")
        key = (source, sampler)
        if key not in self.atlases:
            png, frames = _atlas(self.game_data, source)
            texture = self.glb.add_texture(("mapMeshParticle", *key), png, "image/png")
            _native_mesh_sampler(self, texture, sampler)
            self.atlases[key] = (texture, frames)
        return self.atlases[key]

    def _channel(self, layer, field, sampler_field):
        texture, frames = self._texture(layer, field, sampler_field)
        if len(frames) != 1 or frames[0][4:] != [0, 0, 1, 1]:
            raise ValueError("Unsupported trim on a mesh flow atlas")
        return texture, frames[0][:4]

    def add(self, layer, emitter, position, duration, delay, distances, variant, transform):
        active = layer.get("activeLODS")
        if (not isinstance(active, list) or len(active) != 4 or not any(active)
                or any(type(value) is not bool for value in active)):
            return False
        source_id = layer.get("meshGeometryId")
        if type(source_id) is not int:
            return False
        matrix = _transform_matrix(transform)
        row = None
        for factory in (_mesh_particle_entry, _stationary_mesh_entry, _flow_mesh_entry):
            try:
                row = factory(layer, emitter, matrix, np.asarray(position, dtype=float),
                              1.0, duration, delay)
            except (TypeError, ValueError, KeyError):
                row = None
            if row is not None:
                break
        if row is None:
            return False
        try:
            texture, frames = self._texture(layer, "spritePath", "spriteSampler")
            slope = _soft_depth_slope(layer)
        except (OSError, UnicodeError, ValueError):
            return False
        if not frames:
            return False
        if self.geometry is None:
            self.geometry = Geometry(self.scg_path)
        if source_id not in self.mesh_ids:
            self.mesh_ids[source_id] = _mesh_particle_geometry(self.geometry, self, source_id)
        mesh = self.mesh_ids[source_id]
        if mesh is None:
            return False
        row.update({
            "mesh": mesh, "texture": texture, "rect": frames[0][:4], "playOnce": False,
            "name": layer.get("name", ""),
            "lod": {"distances": distances, "active": active},
        })
        if row.get("fps"):
            row["frames"] = [frame[:4] for frame in frames]
        if row.get("flow") is not None:
            try:
                flow_texture, flow_rect = self._channel(layer, "flowmapPath", "flowmapSampler")
            except (OSError, UnicodeError, ValueError):
                return False
            row["flow"].update(texture=flow_texture, rect=flow_rect)
        if slope is not None:
            row["softDepthSlope"] = slope
        if variant is not None:
            row["mdVariant"] = variant
        self.entries.append(row)
        return True
