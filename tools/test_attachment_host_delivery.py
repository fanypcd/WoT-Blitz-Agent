"""Bound deliveries preserve every receiver and its own callback queue."""
from copy import deepcopy
import hashlib
import json
import unittest

from test_attachment_action_queue import literal, commands
from test_attachment_scenario_trace import scene_for, event
from attachment_scenario_trace import replay


def example():
    nodes = commands(*[(name, "Event", {**event("Custom"), "defaults": {"Event Name": literal("String", name)}})
                       for name in ("onBattleStart", "OnShoot")])
    scene = scene_for(nodes)
    other = deepcopy(scene["#hierarchy"][0])
    other.update(id=5, name="sibling")
    scene["#hierarchy"].append(other)
    raw = json.dumps(scene).encode()
    host = dict(owner=2, additionalOwners=[5], signals=["onBattleStart", "OnShoot"],
                replaySha256="a"*64, effectsSha256="b"*64, vehicle=42)
    rows = [dict(owner=who, at=t, custom=signal)
            for signal, t in (("onBattleStart", 2.), ("OnShoot", 3.)) for who in (2, 5)]
    return raw, dict(schema=1, sceneSha256=hashlib.sha256(raw).hexdigest(), until=4., host=host, events=rows)


def run(raw, trace):
    return replay(raw, trace, effects=({}, "b"*64))


class DeliveryTest(unittest.TestCase):
    def test_order_and_occurrence_identity(self):
        raw, trace = example()
        trace["events"].extend(deepcopy(trace["events"][2:]))
        result = run(raw, trace)
        self.assertEqual(result["status"], "ok")
        self.assertEqual([r["owner"] for r in result["events"]], [2, 5]*3)
        self.assertEqual([r["ordinal"] for r in result["events"]], [0, 0, 0, 0, 1, 1])
        self.assertEqual(result["host"], trace["host"])

    def test_no_partial_injected_or_shifted_delivery(self):
        raw, trace = example()
        a, b, c, d = trace["events"]
        for rows in ([a], [b, a], [a, a], [a, c], [a, b, c], [a, b, a, b],
                     [a, dict(b, at=2.1)], [a, dict(b, custom="OnShoot")], [a, dict(b, delta=1.)],
                     [c, d, a, b], [a, dict(b, owner=5.)], [a, dict(b, owner=True)]):
            with self.subTest(events=rows), self.assertRaises(ValueError):
                run(raw, dict(trace, events=rows))

    def test_only_declared_unique_real_receivers(self):
        raw, trace = example()
        for extra in ([], [5, 5], [2], [True], [6], [5.], None, 5, list(range(32))):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                run(raw, dict(trace, host=dict(trace["host"], additionalOwners=extra)))
        with self.assertRaises(ValueError):
            run(raw, dict(trace, host=dict(trace["host"], signals=["onBattleStart", "OnShoot", "missing"])))


if __name__ == "__main__":
    unittest.main()
