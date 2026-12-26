"""Binary fixtures exercise the actual reader, skin binding and exported transforms."""
from pathlib import Path
import struct
import unittest
from unittest.mock import patch
import zlib

import numpy as np

from export_attachment_motion import add_attachment_animation, read_attachment_clip, read_rigid_track
from export_tank_glb import Glb


def track(uid, values, *, target=2, interpolation=0):
    name = (uid.encode() + b"\0").ljust(8, b"\0")
    data = struct.pack("<B3x4sBBHI", target, b"DVAC", len(values), interpolation, 0, 1)
    return name * 2 + struct.pack("<4sI", b"DVAT", 1) + data + struct.pack(f"<f{len(values)}f", 0., *values)


def clip(version, *tracks, markers=b"\0" * 4):
    data = struct.pack("<fI", 2., len(tracks)) + b"".join(tracks) + markers
    return struct.pack("<4sIII", b"DVAF", version, zlib.crc32(data), len(data)) + data


def wrap(payload):
    return payload + struct.pack("<IIII4s", len(payload), len(payload), zlib.crc32(payload), 0, b"DVPL")


def play(payload, owners):
    glb, records = Glb(), []
    for uid in owners:
        node = glb.node(uid)
        skin = glb.skin([node], np.eye(4).reshape(1, 16))
        glb.skins[skin]["extras"] = {"wotbJointUids": [uid]}
        records.append({"motion": "shared.anim", "skin": skin, "joints": {uid: node}})
    with patch.object(Path, "read_bytes", return_value=wrap(payload)):
        add_attachment_animation(glb, Path("model.sc2"), {"attachmentSkins": records}, initial_clip_pose=True)
    return glb


class ClipTests(unittest.TestCase):
    def test_scale_dimensions_survive_rest_pose_animation_and_rigid_track(self):
        for version, values, expected in ((1, [2.], [2.] * 3), (2, [1., 2., -3.], [1., 2., -3.])):
            payload = clip(version, track("bind", values))
            glb = play(payload, ["bind"])
            self.assertEqual(glb.nodes[0]["scale"], expected)
            self.assertEqual(glb.accessors[glb.animations[0]["samplers"][0]["output"]]["type"], "VEC3")
            with patch.object(Path, "read_bytes", return_value=wrap(payload)):
                _, _, channels = read_rigid_track(Path(f"scale-v{version}.anim"))
            np.testing.assert_array_equal(channels["scale"][1], [expected])

    def test_reject_unknown_encodings_corruption_truncation_and_unsupported_markers(self):
        valid = track("bind", [1., 2., 3.])
        for payload in (clip(1, valid), clip(2, track("bind", [1.])), clip(3, valid),
                        clip(2, valid, markers=b"\1\0\0\0"), clip(2, valid[:-10]), clip(2, valid[:-20]),
                        clip(2, track("bind", [1., 2., 3.], interpolation=1)),
                        clip(2, valid)[:-1] + b"!"):
            with patch.object(Path, "read_bytes", return_value=wrap(payload)), self.assertRaises(ValueError):
                read_attachment_clip(Path("bad.anim"))

    def test_nonfinite_samples_can_only_be_excluded_by_every_proven_skin(self):
        payload = clip(1, track("bind", [1.]), track("other", [2.]),
                       track("absent", [float("nan")] * 4, target=1, interpolation=1))
        glb = play(payload, ["bind", "other"])
        proof = glb.animations[0]["extras"]["wotbMotionBinding"]
        self.assertEqual([r["targets"] for r in proof["tracks"]], [[0], [1], []])
        self.assertEqual(proof["tracks"][-1]["nonFiniteOutside"], ["rotation"])
        self.assertEqual(glb.nodes[1]["scale"], [2.] * 3)
        with self.assertRaisesRegex(ValueError, "samples"):
            play(payload, ["bind", "absent"])
        with patch.object(Path, "read_bytes", return_value=wrap(payload)), self.assertRaisesRegex(ValueError, "samples"):
            read_attachment_clip(Path("mixed.anim"))


if __name__ == "__main__":
    unittest.main()
