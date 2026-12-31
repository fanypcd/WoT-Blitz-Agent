"""Source coordinates are meaningful only on the explicitly simulated rest branch."""
from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np

from export_tank_glb import Glb
from export_attachment_particles import EffectStart, export_attachment_particles


_HIGH = "Quality: [HIGH,HIGHEST]"


def emitter(key, **values):
    return {"##name": "ParticleEmitterNode", "#id": {"$bytes": key.to_bytes(8, "little").hex()}, **values}


def sample():
    layer = dict(activeLODS=[True] * 4, spritePath="a", layerType="particles",
                 isSingle=False, isLooped=False, inheritPosition=True, particleOrientation=1,
                 blending=1, size3d=[1., 1., 1.], life=.2, number=12., startTime=0., endTime=.5)
    disabled = {"isDisabled": True}
    sprite = {**layer, "isSingle": True, "particleOrientation": 4}
    rate = emitter(41, type=0, shockwaveMode=0, layers=[disabled, layer])
    single = emitter(43, type=0, shockwaveMode=0, layers=[sprite, disabled, deepcopy(sprite)])

    def instance(key):
        return {"emitter.position": [0., 0., 0.], "emitter.data": [{"emitter.quality": "Default", "emitter.id": key}]}

    a, b = instance(43), instance(43)
    b["emitter.data"].append({"emitter.quality": _HIGH, "emitter.id": 42})
    fx = {"comp.typename": "ParticleEffectComponent", "pe.effectDuration": 2., "pe.repeatsCount": 0xffffffff,
          "pe.startFromTime": 0., "pe.inheritScale": False, "pe.emitters": [a, b]}
    node = {"name": "lamp", "id": 72, "components": {
        "0": fx, "1": {"comp.typename": "LodComponent", "lc.loddist": {f"distance{i}": 10. * i for i in range(4)}}}}
    scene = {"#hierarchy": [node], "#dataNodes": [rate, emitter(42, clone=True, **{"reference.id": 41}), single]}
    return scene, node, fx


def run_export(scene, node, *, rest=True, value=72, socket=False):
    glb = Glb()
    parent, joint = glb.node("owner"), glb.node("joint")
    glb.nodes[parent]["children"] = [joint]
    frames = [[0, 0, 1, 1, 0, 0, 1, 1]]
    with (patch("export_attachment_particles._atlas", return_value=(b"sprite", frames)),
          patch("export_attachment_flow._atlas", return_value=(b"sprite", frames)),
          patch("export_attachment_particles._stripe_sockets", return_value={id(node): (joint, np.eye(4))}),
          patch("export_attachment_particles.particle_socket_poses",
                return_value={id(node): lambda t: np.eye(4)} if socket else {})):
        rates, sprites, stats = export_attachment_particles(
            scene, Path("scene.sc2.dvpl"), glb, Path("."), effect_starts={id(node): EffectStart(.25, True, 1)},
            branch_nodes={id(node): parent}, mesh_entries=[], stripe_entries=[], path_stripe_entries=[],
            rest_sources={id(node): value} if rest else None)
    assert not rates and not sprites
    return glb.nodes[parent].get("extras", {}), glb.nodes[joint].get("extras", {}), stats


class RestSourcesTest(unittest.TestCase):
    def test_high_precedence_clone_and_original_indices_are_local_to_the_rest_state(self):
        scene, node, _ = sample()
        original = deepcopy(scene)
        regular, _, old = run_export(scene, node, rest=False)
        tagged, _, stats = run_export(scene, node)
        self.assertEqual(stats, {"rendered": 1, "rendered_sprite": 2})
        self.assertEqual(old, stats)
        self.assertEqual(tagged["ambientParticles"][0].pop("restSource"),
                         dict(entity=72, emitter=1, quality=_HIGH, layer=1))
        self.assertEqual([r.pop("restSource") for r in tagged["ambientSprites"]],
                         [dict(entity=72, emitter=0, quality="Default", layer=i) for i in (0, 2)])
        self.assertEqual(regular, tagged)
        self.assertEqual(scene, original)

    def test_native_flow_expansion_cannot_bypass_rest_source_validation(self):
        scene, node, fx = sample()
        fx["pe.emitters"] = fx["pe.emitters"][1:]
        emitter = scene["#dataNodes"][0]
        emitter.update(type=1, size=[1., 1., 1.], emissionVector=[0., 0., 1.])
        layer = emitter["layers"][1]
        layer.update(enableFlow=True, enableFlowAnimation=True, frameOverLifeEnabled=True,
                     loopSpriteAnimation=True, inheritPosition=False, frameOverLifeFPS=10,
                     spriteSampler=0x201150, flowmapSampler=0x201150, flowmapPath="b")
        legacy, _, stats = run_export(scene, node, rest=False)
        self.assertEqual(stats["rendered_native_flow"], 1)
        self.assertEqual(len(legacy["ambientMeshParticles"]), 6)
        tagged, _, stats = run_export(scene, node)
        self.assertNotIn("ambientMeshParticles", tagged)
        self.assertEqual(stats, {"unsupported_rest_layer": 1})

    def test_each_socket_strip_keeps_its_original_inner_layer_index(self):
        scene, node, effect = sample()
        del effect["pe.emitters"][1:]
        child = dict(layerType="particlesStripe", name="same", activeLODS=[True] * 4, inheritPosition=False,
                     particleOrientation=33, spritePath="a", spriteSampler=0x201150, blending=1, life=6.,
                     startTime=0., endTime=.1, stripeStartSize=.5, stripeLifetime=.25,
                     stripeVertexSpawnStep=.01, alphaOverLife=.8)
        inner = {"type": 0, "layers": [child, {"isDisabled": True}, deepcopy(child)]}
        parent = dict(activeLODS=[True] * 4, layerType="superEmitter", inheritPosition=True, isSingle=True,
                      life=7., startTime=0., endTime=7., innerEmitter=inner)
        effect["pe.effectDuration"] = 10000.
        scene["#dataNodes"][-1].update(layers=[{"isDisabled": True}, parent], emissionVector=[0., 0., 0.],
                                      generateOnSurface=False)
        _, socket, stats = run_export(scene, node, socket=True)
        self.assertEqual(stats, {"rendered_socket_stripe": 2})
        self.assertEqual([r["restSource"] for r in socket["wotbPathStripes"]["layers"]],
                         [dict(entity=72, emitter=0, quality="Default", layer=1, inner=i) for i in (0, 2)])
        with patch("export_attachment_particles._socket_stripes", return_value=[{"parent": None}]):
            _, socket, stats = run_export(scene, node, socket=True)
            self.assertEqual(stats, {"unsupported_nested_emitter": 1})
            self.assertNotIn("wotbPathStripes", socket)

    def test_reused_data_id_cannot_silently_redirect_a_clone(self):
        scene, node, _ = sample()
        scene["#dataNodes"].append(deepcopy(scene["#dataNodes"][0]))
        rows, _, stats = run_export(scene, node)
        self.assertEqual(stats, {"rendered_sprite": 2, "skipped_emitter": 1})
        self.assertNotIn("ambientParticles", rows)
        self.assertEqual(run_export(scene, node, rest=False)[2], {"rendered": 1, "rendered_sprite": 2})

    def test_missing_source_unsupported_layer_and_ambiguous_quality_remain_diagnostics(self):
        scene, node, effect = sample()
        self.assertEqual(run_export(scene, node, value=73)[2], {"unsupported_rest_source": 1})
        scene["#dataNodes"][0]["layers"].append({"layerType": "unknown"})
        self.assertEqual(run_export(scene, node)[2], {"rendered": 1, "rendered_sprite": 2, "unsupported_rest_layer": 1})
        choices = effect["pe.emitters"][1]["emitter.data"]
        choices.append(deepcopy(choices[-1]))
        self.assertEqual(run_export(scene, node)[2], {"rendered_sprite": 2, "skipped_emitter": 1})
        scene["#hierarchy"].clear()
        self.assertEqual(run_export(scene, node)[2], {"unsupported_rest_source": 1})


if __name__ == "__main__":
    unittest.main()
