"""Replay a bound Scenario graph with externally observed events and random results.

No PRNG and no arena-id fallback. Every observation names a scene, owner, entry,
execution ordinal and random node. A failed event commits no state changes.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import hashlib
from heapq import heappop, heappush
import json
from math import isfinite
from pathlib import Path
import struct

from attachment_preview_scenario import ChildLookupError, _commands, scenario_parents, unique_script_ids
from attachment_scenario_motion import MotionCallbacks, read_scene_clips
from attachment_scenario_visibility import switch_visibility
from export_tank_camouflage import visit
from export_tank_glb import entity_components


def _trace_float(token):
    # json.loads normally turns e.g. 1e-400 into a valid explicit zero.
    # Mark the reading invalid so dispatch can reject it without consuming
    # earlier observations. Exponent digits do not make a zero nonzero.
    value = float(token)
    if value == 0 and any(d in "123456789" for d in token.lower().partition("e")[0]):
        return None
    return value


def _number(x):
    try:
        return type(x) in (int, float) and isfinite(x)
    except OverflowError:
        # JSON integers need not fit even in a Python float.
        return False


def _tank_observation(value):
    value = _checked("float32", value)
    # Reject impossible external readings rather than manufacturing zero
    # for an equality branch. Leave accepted inputs and angle limits intact.
    try:
        scalar = struct.unpack("<f", struct.pack("<f", value))[0]
    except (OverflowError, struct.error) as exc:
        raise ValueError("invalid float32 host result") from exc
    if not isfinite(scalar) or (value != 0 and scalar == 0):
        raise ValueError("invalid float32 host result")
    return value


def _checked(kind, value):
    valid = {"int64": type(value) is int and -(1 << 63) <= value < (1 << 63),
             "String": type(value) is str, "bool": type(value) is bool, "float32": _number(value),
             "Vector3": isinstance(value, list) and len(value) == 3 and all(map(_number, value))}
    if not valid.get(kind):
        raise ValueError(f"invalid {kind} value")
    return value


class MissingObservation(ValueError):
    def __init__(self, message, key, **details):
        super().__init__(message)
        owner, entry, ordinal, node = key
        self.request = dict(owner=owner, entry=entry, ordinal=ordinal, node=node, **details)


class Execution:
    def __init__(self, session, owner, script, event, ordinal, delta):
        self.script = script
        self.session = session
        self.owner = owner
        self.key = (owner, event, ordinal)
        self.delta = delta
        self.variables = script.get("variables", {})
        self.assigned = session.variables.get(owner, {}).copy()
        self._values_read = 0
        self.switches = session.switches.copy()
        self.cache = {}
        self.pending = []
        self.delayed = []
        self.commands = []
        self.ignored = []
        self.draws = []
        self.observations = set()
        self.reads, self.writes = set(), set()
        self.evaluating = set()
        self.node_ids = {id(node): key for key, node in script["nodes"].items()}

    def remember(self, node, value):
        self.cache[id(node)] = value

    def read(self, node, kind, literal):
        self._values_read += 1
        if self._values_read > 8192:
            raise ValueError("excessive data pin traversal")
        ref = id(node)
        data = node["node"]
        if node["type"] == "ScenarioGetVarNode":
            name = data["scenarioGetVarNode.varPath"]
            self.reads.add(('var', name))
            var = self.variables[name]
            if var["any.type"] != kind:
                raise ValueError("variable type mismatch")
            return _checked(kind, self.assigned.get(name, var["any.value"]))
        if ref in self.cache:
            return _checked(kind, self.cache[ref])
        if ref in self.evaluating or len(self.evaluating) >= 64:
            raise ValueError("cyclic or excessive expression")
        self.evaluating.add(ref)
        try:
            value = self._expression(node, literal)
            return _checked(kind, value)
        finally:
            self.evaluating.remove(ref)

    def _expression(self, node, literal):
        data = node["node"]
        if node["type"] == "ScenarioEventNode" and data.get("ScenarioEventNode.eventName") == "Engine Tick":
            if self.node_ids[id(node)] != self.key[1] or not _number(self.delta) or self.delta < 0:
                raise ValueError("missing tick delta")
            return self.delta
        if node["type"] != "ScenarioFunctionNode":
            raise ValueError("unresolved data pin")
        command = (data["scenarioFunctionNode.className"], data["scenarioFunctionNode.functionName"])
        def get(pin, kind="int64"):
            return _checked(kind, literal(node, pin, kind))
        if command == ("Random", "Random"):
            key = (*self.key, self.node_ids[id(node)])
            limit = get("n")
            observed = self.session.draws.get(key)
            if observed is None:
                raise MissingObservation(f"missing random draw {key}, n={limit}", key, kind="draw", n=limit)
            n, value = observed
            if n != limit or not 0 <= value <= limit:
                raise ValueError(f"incompatible random draw {key}")
            self.remember(node, value)
            self.draws.append(key)
            return value
        if command == ("int64", "Add"):
            return get("a") + get("b")
        if command == ("int64", "=="):
            return get("a") == get("b")
        if command == ("float32", "=="):
            return get("a", "float32") == get("b", "float32")
        if self.signed and command in (("float32", ">="), ("float32", "<=")):
            a, b = get("a", "float32"), get("b", "float32")
            return a >= b if command[1] == ">=" else a <= b
        if command == ("Entity", "GetVisibility") or (
                command[0] == "TankComponent" and command[1] in ("GetSpeed", "GetGunAngle", "GetTurretAngle")):
            key = (*self.key, self.node_ids[id(node)])
            known = switch_visibility(self, node) if command[0] == "Entity" and self.session.bound_visibility else None
            if key not in self.session.observations:
                if known is not None:
                    return known
                raise MissingObservation(f"missing host result {command[1]} at {key}", key,
                                         kind="host", function=command[1])
            raw = self.session.observations[key]
            observed = _checked("bool", raw) if command[0] == "Entity" else _tank_observation(raw)
            if self.signed and command[1] == "GetTurretAngle" and not -180 <= observed <= 180:
                raise ValueError("invalid signed turret angle")
            if known is not None and observed != known:
                raise ValueError(f"conflicting host result GetVisibility at {key}")
            self.observations.add(key)
            return observed
        if command == ("float32", "Multiply"):
            return get("a", "float32") * get("b", "float32")
        if command == ("String", "Merge"):
            # Only the authored integer postfix form is bound here.
            if get("Suffix", "String") != "":
                raise ValueError("unsupported string merge")
            return get("Separator", "String") + str(get("Postfix"))
        raise ValueError(f"unsupported expression {command}")

    def alarm(self, target, delay):
        if not _number(delay) or delay < 0:
            raise ValueError("invalid alarm delay")
        self.pending.append((target["id"], "Alarm Clock", None, delay))

    def switch(self, switch, value):
        if self.switches.get(id(switch), switch.get("ssc.activeState")) != value:
            self.activate(self.session.owners[self.session.targets[id(switch)]], value)
        self.switches[id(switch)] = value
        self.commands.append((8, switch, value))

    def activate(self, target, value):
        self.pending.append((target["id"], "State Activated", value, 0.))

    @property
    def signed(self):
        return self.session.signed is not None and self.owner == self.session.signed.owner

    def control(self, name, target, node, literal):
        if name == "TriggerCustomEvent":
            self.pending.append((target["id"], "Custom", literal(node, "event name", "String"), 0.))
            return
        if name == "MotionResume":
            if not self.signed or target is not self.session.owners[self.owner]:
                raise ValueError("unproven motion resume")
            value = 1
        elif name == "RotateAroundAxis":
            value = [_checked("Vector3", literal(node, "axis", "Vector3")),
                     _checked("float32", literal(node, "angle", "float32"))]
        else:
            if "MotionComponent" not in entity_components(target):
                raise ValueError("missing motion component")
            pin = "speed" if name == "MotionUpdateSpeed" else "timeElapsed"
            value = _checked("float32", literal(node, pin, "float32"))
            if value < 0 and not (self.signed and pin == "speed" and value == -1):
                raise ValueError("negative motion parameter")
        self.commands.append((name, target, value))


class ScenarioSession:
    """One session per source scene and host instance. Rebuild from evidence on rewind."""
    def __init__(self, scene, draws, observations=(), *, clips=None):
        self.scene = scene
        self.scripts = {k: v for component in scene["#sceneComponents"].values() if isinstance(component, dict)
                        for k, v in component.get("ssc.scripts", {}).items()}
        self.parents = scenario_parents(scene)
        self.owners = {}
        self.targets = {}
        self.bindings = {}
        for entity, comps, _ in visit(scene):
            key = entity["id"]
            if type(key) is not int or key in self.owners:
                raise ValueError("missing or ambiguous entity id")
            self.owners[key] = entity
            self.targets[id(entity)] = key
            if "StateSwitcherComponent" in comps:
                self.targets[id(comps["StateSwitcherComponent"])] = key
            if "ScenarioComponent" in comps:
                self.bindings[key] = self.scripts[comps["ScenarioComponent"]["scenario.scriptId"]]
        self.draws = {}
        for row in draws:
            key = (row["owner"], row["entry"], row["ordinal"], row["node"])
            if (not isinstance(key[1], str) or not isinstance(key[3], str) or key in self.draws
                    or any(type(row[k]) is not int for k in ("owner", "ordinal", "n", "value"))
                    or row["ordinal"] < 0):
                raise ValueError("duplicate or malformed observation")
            self.draws[key] = row["n"], row["value"]
        self.used = set()
        self.observations = {}
        for row in observations:
            key = (row["owner"], row["entry"], row["ordinal"], row["node"])
            if (type(key[0]) is not int or not isinstance(key[1], str) or type(key[2]) is not int
                    or key[2] < 0 or not isinstance(key[3], str) or key in self.observations):
                raise ValueError("duplicate or malformed host result")
            self.observations[key] = row["value"]
        self.readings = set()
        self.ordinals = defaultdict(int)
        self.variables = {}
        self.switches = {}
        self.bound_visibility = False
        self.neutral_added = {}  # Immutable source proofs only, never a record of dispatch.
        self.link_indices = {}  # Authored wires, scoped to this session and shared only by the same graph.
        self.switch_times = {}
        self.revisions = {}
        self.clocks = {}
        self.motion = MotionCallbacks(self, clips) if clips is not None else None

    @classmethod
    def from_trace(cls, scene_bytes, trace, *, clips=None):
        # Visibility inference belongs only to a digest-bound Scenario replay.
        # The independent preview compilers do not own this session's history.
        if trace.get("schema") != 1 or trace.get("sceneSha256") != hashlib.sha256(scene_bytes).hexdigest():
            raise ValueError("trace schema or scene digest mismatch")
        scene = json.loads(scene_bytes)
        if "host" in trace:
            _check_host_scripts(scene)
        session = cls(scene, trace.get("draws", ()), trace.get("observations", ()), clips=clips)
        session.bound_visibility = True
        return session

    def resolve(self, target, event, arg, delay):
        matches = []
        for key, row in self.bindings.get(target, {}).get("nodes", {}).items():
            if row["type"] != "ScenarioEventNode" or row["node"]["ScenarioEventNode.eventName"] != event:
                continue
            pin = {"Custom": "Event Name", "State Activated": "State"}.get(event)
            defaults = row["node"].get("defaults", {})
            if event == "Custom":
                name = defaults.get(pin)
                if (not isinstance(name, dict) or name.get("any.type") != "String"
                        or not isinstance(name.get("any.value"), str)):
                    raise ValueError("invalid Custom event name")
            if pin and defaults[pin]["any.value"] != arg:
                continue
            if event == "Alarm Clock" and defaults:
                raise ValueError("unsupported alarm discriminator")
            matches.append(key)
        if self.motion and (request := self.motion.bound.requests.get((target, event, arg))):
            matches.append(request)
        if not matches and event not in ("State Activated", "Motion Fragment Start"):
            raise ValueError(f"unbound {event} event")
        return target, tuple(matches), delay

    def _enqueue(self, at, owner, keys, delta=None, chain=(), custom=None, guard=()):
        if (not _number(at) or at < 0 or type(owner) is not int or not keys
                or not all(type(k) is str and k for k in keys) or self.serial + len(keys) > 8192):
            raise ValueError("invalid input or event budget")
        heappush(self.queue, (at, self.serial, owner, keys, delta, chain, custom, guard))
        self.serial += len(keys)

    def run(self, inputs, until):
        """Bind one stream. All equal-time external inputs precede newly queued callbacks."""
        if len(inputs) > 8192 or hasattr(self, "queue"):
            raise ValueError("invalid budget or already bound Scenario timeline")
        from camouflage_turret_motion import signed_trace
        self.signed = signed_trace(self, inputs)
        self.queue, self.events, self.blocked = [], [], []
        self.serial = 0
        self.time = 0.
        self.snapshots = []
        for row in inputs:
            if "added" in row:
                if row["added"] is not True or "entry" in row or "custom" in row:
                    raise ValueError("ambiguous Added event")
                if self.motion and row["owner"] in self.motion.loops:
                    keys = ("ActionComponent/added",)
                else:
                    _, keys, _ = self.resolve(row["owner"], "Added", None, 0.)
            elif "custom" in row:
                if "entry" in row or not isinstance(row["custom"], str) or not row["custom"]:
                    raise ValueError("ambiguous custom event")
                _, keys, _ = self.resolve(row["owner"], "Custom", row["custom"], 0.)
            else:
                if self.motion and str(row["entry"]).startswith("ActionComponent/"):
                    raise ValueError("component actions require an authored signal")
                keys = (row["entry"],)
            self._enqueue(row["at"], row["owner"], keys, row.get("delta"), custom=row.get("custom"))
        self._save()
        return self.seek(until)

    def _save(self):
        # Values are immutable after commit. Each execution works on new maps.
        self.snapshots.append((self.time, len(self.events), len(self.blocked), self.serial,
                               self.queue.copy(), self.ordinals.copy(), self.variables.copy(),
                               self.switches.copy(), self.switch_times.copy(), self.used.copy(),
                               self.readings.copy(), self.revisions.copy(), self.clocks.copy()))

    def _restore(self, until):
        while self.snapshots[-1][0] > until:
            self.snapshots.pop()
        (self.time, count, errors, self.serial, queue, ordinals, variables,
         switches, switch_times, used, readings, revisions, clocks) = self.snapshots[-1]
        self.revisions, self.clocks = revisions.copy(), clocks.copy()
        del self.events[count:]
        del self.blocked[errors:]
        self.queue, self.ordinals, self.variables = queue.copy(), ordinals.copy(), variables.copy()
        self.switches, self.used, self.readings = switches.copy(), used.copy(), readings.copy()
        self.switch_times = switch_times.copy()

    def seek(self, until):
        if not _number(until) or until < 0:
            raise ValueError("invalid trace interval")
        if until < self.time:
            self._restore(until)
        while self.queue and self.queue[0][0] <= until:
            self._dispatch(*heappop(self.queue))
            _, count, errors = self.snapshots[-1][:3]
            if len(self.events) + len(self.blocked) - count - errors >= 256:
                self._save()
        self.time = until
        unused = sorted(self.draws.keys() - self.used)
        unused_host = sorted(self.observations.keys() - self.readings)
        result = dict(events=deepcopy(self.events), blocked=deepcopy(self.blocked), used=len(self.used),
                      unused=unused, unusedHost=unused_host,
                      status="review" if self.blocked or unused or unused_host else "ok")
        if self.signed and len(self.events) >= 2 and result["status"] == "ok":
            result["signedMotionOwners"] = [self.signed.owner]
        return result

    def _dispatch(self, at, _serial, owner, keys, delta, chain, custom, guard):
        self.time = at
        if any(self.revisions.get(i, 0) != version for i, version in guard):
            return
        batch, following = [], []
        subscriptions = []
        reads, writes = set(), set()
        path = (*chain, (owner, keys))
        try:
            for key in keys:
                ordinal = self.ordinals[owner, key]
                self.ordinals[owner, key] += 1
                script = self.bindings.get(owner, {"nodes": {}})
                nodes = script["nodes"]
                tx = Execution(self, owner, script, key, ordinal, delta)
                if self.motion is None or not self.motion.execute(tx, key, bool(guard), batch):
                    entry = nodes[key]
                    if entry["type"] != "ScenarioEventNode":
                        raise ValueError("invalid entry")
                    _commands(nodes, self.owners[owner], entry, alarm=False, parents=self.parents,
                              variables=tx.variables, execution=tx)
                commands = [(kind, self.targets[id(target)], value) for kind, target, value in tx.commands]
                # Receivers of an unqualified event see the same state. Only
                # commit independent effects; never pick a winner by node id.
                for kind, target, _ in tx.commands:
                    tx.writes.add(("switch" if kind == 8 else "entity", id(target)))
                if tx.writes & (writes | reads) or tx.reads & writes:
                    raise ValueError("conflicting event receivers")
                reads.update(tx.reads)
                writes.update(tx.writes)
                if self.motion:
                    tx.pending.extend((target, "Motion Fragment Start", None, 0.) for kind, target, _ in commands if kind == 6)
                for pending in tx.pending:
                    target, entries, delay = self.resolve(*pending)
                    if entries:
                        if not delay and ((target, entries) in path or len(path) >= 256):
                            raise ValueError("same-time event cycle or excessive chain")
                        if not _number(at + delay) or (delay > 0 and at + delay <= at):
                            raise ValueError("invalid event deadline")
                        binding = None
                        if self.motion and pending[1] == "State Activated":
                            component = entity_components(self.owners[target])["StateSwitcherComponent"]
                            if tx.switches.get(id(component)) != pending[2]:
                                continue
                            binding = id(component)
                        elif self.motion and pending[1] == "Motion Fragment Start":
                            binding = id(self.owners[target])
                        subscriptions.append((binding, (at + delay, target, entries, None, () if delay else path)))
                batch.append((tx, commands))
            if self.signed:
                self.signed.check(self, batch, custom)
            if self.motion:
                revisions, clocks, callbacks = self.motion.plan(self, batch, at)
            for binding, item in subscriptions:
                stamp = ((binding, revisions.get(binding, 0)),) if binding is not None else ()
                following.append((*item, None, stamp))
            if self.motion:
                following.extend(callbacks)
            if self.serial + sum(len(item[2]) for item in following) > 8192:
                raise ValueError("excessive event budget")
        except (ValueError, TypeError, KeyError, RecursionError) as exc:
            item = dict(at=at, owner=owner, entry=key, ordinal=ordinal, reason=str(exc))
            if isinstance(exc, MissingObservation):
                item["required"] = exc.request
            elif isinstance(exc, ChildLookupError):
                # An explicit parent can resolve to the scene container. Do
                # not alias it to entity 0 or silently search from the owner.
                root = None if exc.root is self.scene else self.targets[id(exc.root)]
                item["lookup"] = dict(node=tx.node_ids[id(exc.node)], method=exc.method, root=root,
                                      name=exc.name, matches=exc.count)
            self.blocked.append(item)
            return
        if self.motion:
            self.revisions, self.clocks = revisions, clocks
        for index, (tx, commands) in enumerate(batch):
            self.variables.setdefault(owner, {})
            for kind, target in tx.writes:
                if kind == "var":
                    self.variables[owner] = {**self.variables[owner], target: tx.assigned[target]}
                elif kind == "switch":
                    if self.bound_visibility:
                        component = entity_components(self.owners[self.targets[target]])["StateSwitcherComponent"]
                        if self.switches.get(target, component.get("ssc.activeState")) != tx.switches[target]:
                            self.switch_times[target] = at
                    self.switches[target] = tx.switches[target]
            self.used.update(tx.draws)
            self.readings.update(tx.observations)
            self.events.append(dict(at=at, owner=owner, entry=tx.key[1], ordinal=tx.key[2], commands=commands,
                                    draws=[dict(node=k[-1], n=self.draws[k][0], value=self.draws[k][1])
                                           for k in tx.draws]))
            if custom is not None and index == 0:
                self.events[-1]["custom"] = custom
            if tx.ignored:
                self.events[-1]["ignored"] = tx.ignored
        for item in following:
            self._enqueue(*item)


def _check_host_scripts(scene):
    # Both dictionaries are flattened during session creation. Check their
    # source identities first, including actors reached only by a callback.
    if not unique_script_ids(scene):
        raise ValueError("ambiguous host script definition")
    for entity, _, _ in visit(scene):
        kinds = Counter(c.get("comp.typename") for c in entity.get("components", {}).values()
                        if isinstance(c, dict))
        if kinds["ScenarioComponent"] > 1 or kinds["ActionComponent"] > 1:
            raise ValueError("ambiguous host receiver component")


def _check_action_receiver(session, owner, host):
    """A script must not mask an incomplete action binding for the same signal."""
    def slots(table, field, *metadata):
        count = table.get(field) if isinstance(table, dict) else None
        if type(count) is not int or count <= 0 or count != len(table) - len(metadata) - 1:
            raise ValueError("invalid component count")
        names = [f"{i:04d}" for i in range(count)]
        if table.keys() != {field, *metadata, *names}:
            raise ValueError("invalid component slots")
        return (table[name] for name in names)

    entity = session.owners[owner]
    components = entity.get("components")
    # Legacy script-only inputs can lack a count. Always check a declared
    # table before deciding whether the actor has an action receiver.
    legacy = "count" not in components and owner in session.bindings
    records = components.values() if legacy else slots(components, "count")
    kinds = set()
    table = None
    for component in records:
        kind = component.get("comp.typename") if isinstance(component, dict) else None
        if not isinstance(kind, str) or not kind or kind in kinds:
            raise ValueError("invalid or duplicate receiver component")
        kinds.add(kind)
        if kind == "ActionComponent":
            if legacy:
                raise ValueError("missing receiver component count")
            table = component
        elif "ac.actionCount" in component:
            raise ValueError("misidentified action component")
    if table is None and owner in session.bindings:
        return

    counts = Counter()
    for row in slots(table, "ac.actionCount", "comp.typename"):
        if not isinstance(row, dict) or type(row.get("act.event")) is not int or type(row.get("act.type")) is not int:
            raise ValueError("invalid action slot")
        if row["act.event"] == 2:
            signal = row.get("act.userEventId")
            if not isinstance(signal, str) or not signal:
                raise ValueError("missing component signal")
            counts[signal] += 1

    # A request can exist even if ambiguous targets prevented compilation.
    bound = session.motion.bound
    for signal in host["signals"]:
        if not counts[signal] and owner in session.bindings:
            continue  # resolve() still requires the script entry.
        key = owner, "Custom", signal
        if (not counts[signal] or key not in bound.requests or key in bound.unsupported
                or len(bound.groups.get(key, ())) != counts[signal]):
            raise ValueError("missing or incomplete component receiver")


def _check_host_events(session, host, events, until):
    # Every source occurrence is expanded contiguously, preserving the caller's
    # explicit order. Never infer listeners from names or broadcast implicitly.
    owners = [host["owner"]]
    multiple = "additionalOwners" in host
    if multiple:
        extra = host["additionalOwners"]
        if not isinstance(extra, list) or not 1 <= len(extra) < 32:
            raise ValueError("invalid additional owners")
        owners.extend(extra)
    if (not all(type(n) is int and abs(n) < 2**53 and n in session.owners for n in owners)
            or len(set(owners)) != len(owners)):
        raise ValueError("missing or duplicate receiver")
    for owner in owners:
        _check_action_receiver(session, owner, host)
        for signal in host["signals"]:
            session.resolve(owner, "Custom", signal, 0.)
    if not isinstance(events, list) or len(events) > 8192 or len(events) % len(owners):
        raise ValueError("incomplete host delivery")
    last = -1.
    started = False
    for i, row in enumerate(events):
        slot = i % len(owners)
        if (not isinstance(row, dict) or type(row.get("owner")) is not int or row["owner"] != owners[slot]
                or row.get("custom") not in host["signals"] or not _number(row.get("at"))
                or not 0 <= row["at"] <= until):
            raise ValueError("invalid replay host event")
        # Only the single-receiver observation format carries an explicit tick.
        fields = {"at", "owner", "custom"}
        if not multiple and "delta" in row:
            if not _number(row["delta"]) or row["delta"] < 0:
                raise ValueError("invalid host tick delta")
            fields.add("delta")
        first = events[i - slot]
        if (row.keys() != fields or row["at"] < last or row["at"] != first["at"]
                or row["custom"] != first["custom"]):
            raise ValueError("inconsistent host delivery")
        if not slot and row["custom"] == "onBattleStart":
            if started:
                raise ValueError("duplicate battle start")
            started = True
        last = row["at"]


def replay(scene_bytes, trace, *, effects=None):
    session = ScenarioSession.from_trace(scene_bytes, trace, clips=effects[0] if effects else None)
    result = {"schema": 1, "sceneSha256": trace["sceneSha256"], "until": trace["until"]}
    if effects:
        result["effectsSha256"] = effects[1]
        result["motionClocks"] = session.motion.clocks(session)
    if "host" in trace:
        host = trace["host"]
        if (not isinstance(host, dict) or type(host.get("owner")) is not int
                or type(host.get("vehicle")) is not int or host["vehicle"] <= 0
                or not isinstance(host.get("replaySha256"), str) or len(host["replaySha256"]) != 64
                or any(ch not in "0123456789abcdef" for ch in host["replaySha256"])
                or not isinstance(host.get("signals"), list) or not all(type(s) is str and s for s in host["signals"])
                or len(set(host["signals"])) != len(host["signals"]) or not trace["events"]
                or not _number(trace["until"])):
            raise ValueError("invalid replay host binding")
        digest = host.get("effectsSha256")
        if (session.motion is None or not effects or not isinstance(digest, str) or len(digest) != 64
                or any(ch not in "0123456789abcdef" for ch in digest) or digest != effects[1]):
            raise ValueError("a host trace requires the matching effects index")
        _check_host_events(session, host, trace["events"], trace["until"])
        result["host"] = host
    result.update(session.run(trace["events"], trace["until"]))
    if "signedMotionOwners" in result:
        digest = result["effectsSha256"]
        if not isinstance(digest, str) or len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
            raise ValueError("invalid signed motion effects digest")
    return result


def audit(directory):
    """Probe each declared entry once in a fresh scene, with no random observations."""
    counts = Counter()
    failures = []
    for path in sorted(directory.rglob("*.sc2.json")):
        scene = json.loads(path.read_bytes())
        counts["scenes"] += 1
        if not any("ScenarioComponent" in c for _, c, _ in visit(scene)):
            continue
        session = ScenarioSession(scene, ())
        counts["bindings"] += len(session.bindings)
        for owner, script in session.bindings.items():
            for key, entry in script["nodes"].items():
                if entry["type"] != "ScenarioEventNode":
                    continue
                host = ScenarioSession(scene, ())
                report = host.run([dict(at=0., owner=owner, entry=key, delta=1 / 60)], 8.)
                counts[report["status"]] += 1
                if report["blocked"]:
                    failures.append(dict(scene=path.relative_to(directory).as_posix(), owner=owner,
                                         entry=key, blocked=report["blocked"]))
    if not counts["bindings"]:
        raise ValueError("No bound Scenario scripts")
    return dict(status="review" if failures else "ok", counts=counts, diagnostics=failures)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene", type=Path)
    parser.add_argument("trace", type=Path, nargs="?")
    parser.add_argument("--audit", action="store_true", help="Audit a directory of exported SC2 JSON files")
    parser.add_argument("--effects", type=Path, help="Bind motion clocks from effects/index.json")
    args = parser.parse_args()
    if args.audit == (args.trace is not None):
        parser.error("supply a scene and trace, or --audit and the scene folder")
    if args.audit and args.effects:
        parser.error("--effects requires a single scene")
    metadata = read_scene_clips(args.scene, args.effects) if args.effects else None
    if args.audit:
        report = audit(args.scene)
    else:
        trace = json.loads(args.trace.read_bytes(), parse_float=_trace_float)
        report = replay(args.scene.read_bytes(), trace, effects=metadata)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(0 if report["status"] == "ok" else 2)
