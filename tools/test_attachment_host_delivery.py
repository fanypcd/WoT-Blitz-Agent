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


def action(signal, name="*** Self ***"):
    return {"act.event": 2, "act.userEventId": signal, "act.type": 1, "act.entityName": name,
            "act.delay": 0., "act.delayVariation": 0., "act.stopAfterNRepeats": 1}


def group(*rows):
    return {"comp.typename": "ActionComponent", "ac.actionCount": len(rows),
            **{f"{i:04d}": row for i, row in enumerate(rows)}}


def mixed():
    raw, trace = example()
    scene = json.loads(raw)
    parent, child = scene["#hierarchy"]
    scene["#hierarchy"] = [parent]
    parent["#hierarchy"] = [child]
    signals = trace["host"]["signals"]
    components = parent["components"]
    parent["components"] = {"count": 3, "0000": components["0"], "0001": components["1"],
                            "0002": group(*(action(signal, "sibling") for signal in signals))}
    child["components"] = {"count": 2, "0000": group(*(action(signal) for signal in signals)),
                           "0001": {"comp.typename": "ParticleEffectComponent"}}
    return scene, trace


def deliver(scene, trace):
    raw = json.dumps(scene).encode()
    return run(raw, dict(trace, sceneSha256=hashlib.sha256(raw).hexdigest()))


class DeliveryTest(unittest.TestCase):
    def test_explicit_component_receiver_and_script_each_start_the_same_target(self):
        scene, trace = mixed()
        result = deliver(scene, trace)
        self.assertEqual(result["status"], "ok")
        self.assertEqual([row["owner"] for row in result["events"] if "custom" in row], [2, 5, 2, 5])
        self.assertEqual([(row["owner"], row["commands"]) for row in result["events"] if row["commands"]],
                         [(2, [(1, 5, 1)]), (5, [(1, 5, 1)])] * 2)
        self.assertEqual([row["entry"] for row in result["events"] if not row["commands"]],
                         ["onBattleStart", "OnShoot"])
        trace["host"].update(owner=5, additionalOwners=[2])
        trace["events"] = [trace["events"][i] for i in (1, 0, 3, 2)]
        result = deliver(scene, trace)
        self.assertEqual([row["owner"] for row in result["events"] if row["commands"]], [5, 2, 5, 2])

    def test_numbered_slots_fix_command_order_across_json_key_permutations(self):
        scene, trace = mixed()
        child = scene["#hierarchy"][0]["#hierarchy"][0]
        start = action("OnShoot")
        table = group(action("onBattleStart"), start, {**start, "act.type": 4})
        child["components"]["0000"] = table
        for owners in ([2, 5], [5, 2], [5]):
            sample = deepcopy(trace)
            sample["host"]["owner"] = owners[0]
            if len(owners) == 1:
                del sample["host"]["additionalOwners"]
            else:
                sample["host"]["additionalOwners"] = owners[1:]
            sample["events"] = [dict(owner=who, at=3., custom="OnShoot") for who in owners]
            reference = None
            for reverse in (False, True):
                with self.subTest(owners=owners, reverse=reverse):
                    child["components"]["0000"] = dict(reversed(list(table.items()))) if reverse else table
                    result = deliver(scene, sample)
                    self.assertEqual(result["status"], "ok")
                    event, = [row for row in result["events"] if row["owner"] == 5]
                    self.assertEqual(event["commands"], [(1, 5, 1), (4, 5, 0)])
                    if reference is not None:
                        self.assertEqual(result["events"], reference)
                    reference = result["events"]

    def test_reordering_different_signals_preserves_their_receipt_ids(self):
        scene, trace = mixed()
        expected = deliver(scene, trace)
        self.assertEqual(expected["status"], "ok")
        parent = scene["#hierarchy"][0]
        for actor, slot in ((parent["#hierarchy"][0], "0000"), (parent, "0002")):
            table = actor["components"][slot]
            actor["components"][slot] = dict(reversed(list(table.items())))
            result = deliver(scene, trace)
            self.assertEqual(result["events"], expected["events"])

    def test_component_delay_is_queued_once_per_source_occurrence(self):
        scene, trace = mixed()
        row = scene["#hierarchy"][0]["#hierarchy"][0]["components"]["0000"]["0001"]
        row["act.delay"] = .25
        trace["events"] = trace["events"][2:] * 2
        result = deliver(scene, trace)
        self.assertEqual(result["status"], "ok")
        self.assertEqual([(e["at"], e["owner"], e["ordinal"]) for e in result["events"] if e["commands"]],
                         [(3., 2, 0), (3., 2, 1), (3.25, 5, 0), (3.25, 5, 1)])

    def test_no_implicit_component_delivery_or_reordering(self):
        scene, trace = mixed()
        first, second = trace["events"][:2]
        for rows in ([first], [second, first], [first, first], [first, dict(second, custom="OnShoot")]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                deliver(scene, dict(trace, events=rows))
        del trace["host"]["additionalOwners"]
        for row in (first, second):
            trace["host"]["owner"] = row["owner"]
            result = deliver(scene, dict(trace, events=[row]))
            self.assertEqual(result["status"], "ok")
            self.assertEqual([(e["owner"], e["commands"]) for e in result["events"] if e["commands"]],
                             [(row["owner"], [(1, 5, 1)])])

    def test_all_declared_component_signals_must_bind_even_when_not_delivered(self):
        for change in ({"act.userEventId": "Other"}, {"act.event": 1}, {"act.type": 99},
                       {"act.type": True}, {"act.event": 2.}, {"act.entityName": "missing"},
                       {"act.delayVariation": 1.}, {"act.stopAfterNRepeats": False}):
            scene, trace = mixed()
            table = scene["#hierarchy"][0]["#hierarchy"][0]["components"]["0000"]
            table["0001"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                deliver(scene, dict(trace, events=trace["events"][:2]))
        scene, trace = mixed()
        child = scene["#hierarchy"][0]["#hierarchy"][0]
        table = child["components"]["0000"]
        table.update({"ac.actionCount": 3, "0002": action("OnShoot", "duplicate")})
        child["#hierarchy"] = [dict(id=key, name="duplicate", components={
            "0000": {"comp.typename": "ParticleEffectComponent"}, "count": 1}) for key in (6, 7)]
        with self.assertRaises(ValueError):
            deliver(scene, trace)
        child["#hierarchy"].pop()
        result = deliver(scene, trace)
        # The self start includes descendants. The separate named action
        # starts the child a second time. Do not collapse either request.
        self.assertEqual(result["events"][-1]["commands"], [(1, 5, 1), (1, 6, 1), (1, 6, 1)])

    def test_malformed_action_or_component_inventory_and_unverified_effects(self):
        for change in (lambda c: c.update(count=1),
                       lambda c: c.update({"count": 3, "0002": deepcopy(c["0000"])}),
                       lambda c: c["0000"].update({"ac.actionCount": 3}),
                       lambda c: c["0000"].update({"0002": c["0000"].pop("0001")}),
                       lambda c: c["0000"].update({"0001": {}}),
                       lambda c: c["0000"].update({"comp.typename": "OtherComponent"})):
            scene, trace = mixed()
            change(scene["#hierarchy"][0]["#hierarchy"][0]["components"])
            with self.subTest(change=change), self.assertRaises(ValueError):
                deliver(scene, trace)
        scene, trace = mixed()
        raw = json.dumps(scene).encode()
        trace["sceneSha256"] = hashlib.sha256(raw).hexdigest()
        for effects in (None, ({}, "c"*64), ({}, "invalid")):
            if effects and effects[1] == "invalid":
                trace["host"]["effectsSha256"] = "invalid"
            with self.subTest(effects=effects), self.assertRaises(ValueError):
                replay(raw, trace, effects=effects)

    def test_single_receiver_preserves_ticks_and_same_time_shots_but_not_duplicate_starts(self):
        raw, trace = example()
        del trace["host"]["additionalOwners"]
        start, shot = trace["events"][::2]
        result = run(raw, dict(trace, events=[dict(start, delta=1 / 60), shot, shot]))
        self.assertEqual(result["status"], "ok")
        self.assertEqual([e["ordinal"] for e in result["events"]], [0, 0, 1])
        for rows in ([shot, start], [start, start], [shot, dict(shot, added=False)],
                     [dict(shot, delta=-1)], [dict(shot, delta=True)], [dict(shot, delta=float("nan"))],
                     [dict(shot, delta=None)], [dict(shot, extra=True)]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                run(raw, dict(trace, events=rows))

    def test_single_receiver_requires_unused_signals(self):
        for owner in (2, 5):
            scene, trace = mixed()
            trace["host"].pop("additionalOwners")
            trace["host"]["owner"] = owner
            trace["events"] = [dict(owner=owner, at=1., custom="OnShoot")]
            with self.subTest(owner=owner):
                self.assertEqual(deliver(scene, trace)["status"], "ok")
                trace["host"]["signals"].append("Missing")
                with self.assertRaises(ValueError):
                    deliver(scene, trace)

    def test_single_component_receiver_checks_the_declared_count(self):
        scene, trace = mixed()
        trace["host"].pop("additionalOwners")
        trace["host"]["owner"] = 5
        trace["events"] = [dict(owner=5, at=1., custom="OnShoot")]
        child = scene["#hierarchy"][0]["#hierarchy"][0]
        child["components"]["0000"]["ac.actionCount"] = 1
        with self.assertRaises(ValueError):
            deliver(scene, trace)

    def test_single_script_cannot_use_an_invalid_matching_effects_digest(self):
        raw, trace = example()
        del trace["host"]["additionalOwners"]
        trace["events"] = trace["events"][::2]
        for digest in ("bad", "x"*64, None):
            trace["host"]["effectsSha256"] = digest
            with self.subTest(digest=digest), self.assertRaises(ValueError):
                replay(raw, trace, effects=({}, digest))

    def test_script_cannot_hide_malformed_action_inventory_or_unbound_declared_actions(self):
        for multiple in (False, True):
            for defect in ("count", "component", "partial"):
                with self.subTest(multiple=multiple, defect=defect):
                    scene, trace = mixed()
                    trace["events"] = trace["events"][2:]
                    if not multiple:
                        del trace["host"]["additionalOwners"]
                        trace["events"] = trace["events"][:1]
                    self.assertEqual(deliver(scene, trace)["status"], "ok")
                    components = scene["#hierarchy"][0]["components"]
                    table = components["0002"]
                    if defect == "count":
                        table["ac.actionCount"] += 1
                    elif defect == "component":
                        components["count"] += 1
                    else:
                        table["0000"]["act.type"] = 99
                    with self.assertRaises(ValueError):
                        deliver(scene, trace)

    def test_mixed_owner_can_have_a_script_only_signal(self):
        scene, trace = mixed()
        scene["#hierarchy"][0]["components"]["0002"] = group(action("OnShoot", "sibling"))
        result = deliver(scene, trace)
        self.assertEqual(result["status"], "ok")
        self.assertEqual([row["owner"] for row in result["events"] if row["commands"]], [5, 2, 5])

    def test_host_rejects_ambiguous_script_definitions_and_bindings_in_either_order(self):
        for duplicate in ("script", "component"):
            for reverse in (False, True):
                for joint in (False, True):
                    with self.subTest(duplicate=duplicate, reverse=reverse, joint=joint):
                        raw, trace = example()
                        scene = json.loads(raw)
                        if not joint:
                            del trace["host"]["additionalOwners"]
                            trace["events"] = trace["events"][::2]
                        definitions = scene["#sceneComponents"]
                        scripts = definitions["0"]["ssc.scripts"]
                        other = deepcopy(scripts["x"])
                        other["nodes"]["alternative"] = other["nodes"].pop("OnShoot")
                        if duplicate == "script":
                            definitions["1"] = {"ssc.scripts": {"x": other}}
                            if reverse:
                                scene["#sceneComponents"] = dict(reversed(list(definitions.items())))
                        else:
                            scripts["y"] = other
                            target = scene["#hierarchy"][-1 if joint else 0]
                            table = {"count": 2, "0000": target["components"]["0"],
                                     "0001": {"comp.typename": "ScenarioComponent", "scenario.scriptId": "y"}}
                            target["components"] = dict(reversed(list(table.items()))) if reverse else table
                        with self.assertRaises(ValueError):
                            deliver(scene, trace)

    def test_duplicate_action_components_cannot_hide_on_a_callback_target(self):
        scene, trace = mixed()
        del trace["host"]["additionalOwners"]
        trace["events"] = trace["events"][::2]
        target = scene["#hierarchy"][0]["#hierarchy"][0]
        target["components"]["0002"] = group(action("OnShoot"))
        target["components"]["count"] += 1
        with self.assertRaisesRegex(ValueError, "ambiguous host receiver"):
            deliver(scene, trace)

    def test_host_custom_name_requires_a_string_discriminator(self):
        raw, trace = example()
        scene = json.loads(raw)
        nodes = scene["#sceneComponents"]["0"]["ssc.scripts"]["x"]["nodes"]
        name = nodes["OnShoot"]["node"]["defaults"]["Event Name"]
        name["any.type"] = "int64"
        with self.assertRaises(ValueError):
            deliver(scene, trace)

    def test_malformed_component_cannot_turn_a_mixed_receiver_into_a_script_only_one(self):
        for joint in (False, True):
            for defect in ("missing", "untyped", "renumbered", "wrong-kind"):
                with self.subTest(joint=joint, defect=defect):
                    scene, trace = mixed()
                    if not joint:
                        del trace["host"]["additionalOwners"]
                        trace["events"] = trace["events"][::2]
                    components = scene["#hierarchy"][0]["components"]
                    valid = deliver(scene, trace)
                    self.assertEqual(valid["status"], "ok")
                    self.assertEqual(sum(len(e["commands"]) for e in valid["events"]), 4 if joint else 2)
                    if defect == "missing":
                        del components["0002"]
                    elif defect == "untyped":
                        del components["0002"]["comp.typename"]
                    elif defect == "renumbered":
                        components["0004"] = components.pop("0002")
                    else:
                        components["0002"]["comp.typename"] = "TransformComponent"
                    with self.assertRaises(ValueError):
                        deliver(scene, trace)

    def test_numbered_and_legacy_script_only_receivers(self):
        raw, trace = example()
        scene = json.loads(raw)
        reference = deliver(scene, trace)
        self.assertEqual(reference["status"], "ok")
        for actor in scene["#hierarchy"]:
            rows = actor["components"]
            actor["components"] = {"count": 2, "0000": rows["0"], "0001": rows["1"]}
        self.assertEqual(deliver(scene, trace)["events"], reference["events"])
        scene["#hierarchy"][0]["components"]["count"] = 3
        with self.assertRaises(ValueError):
            deliver(scene, trace)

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
