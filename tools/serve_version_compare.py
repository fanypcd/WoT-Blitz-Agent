#!/usr/bin/env python3
"""Serve request-time version diffs from the asset origin's published datasets."""
from __future__ import annotations

import argparse
import json
import logging
import pathlib
import re
import sys
import threading
from collections import OrderedDict
from concurrent.futures import Future
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock
from urllib.parse import urlsplit

_TOOLS_DIR = pathlib.Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from asset_release import DATASET_ID_RE, ReleaseError, content_digest, load_manifest, load_version, manifest_sha256  # noqa: E402
from version_diff import DiffError, MapNotInPair, compare_pair, load_json, map_detail  # noqa: E402

RELEASE = r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}"
RESOURCE = r"(?:summary|items|meta)\.json|(?:tanks|maps)/[0-9]+\.json"
ROUTE = re.compile(rf"/compare/v1/([^/]+)/({RELEASE})/([^/]+)/({RELEASE})/({RESOURCE})")


class RequestError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class Comparisons:
    def __init__(self, datasets: pathlib.Path, asset_root: pathlib.Path | None = None,
                 *, max_results: int = 64, max_inflight: int = 4, warm_reverse: bool = True,
                 lazy_maps: bool = True):
        self.datasets = datasets.resolve()
        self.asset_root = asset_root.resolve() if asset_root else self.datasets.parent
        if not self.datasets.is_relative_to(self.asset_root):
            raise ValueError("datasets root must be inside the asset root")
        # 冷计算一次要加载两份数据集的全部坦克/地图（实测 4-15s），缓存必须装下全部
        # 有序配对（N 个 dataset 即 N*(N-1) 条），否则被挤出的配对会整段重算。
        self.max_results = max_results
        self.max_inflight = max_inflight
        self.warm_reverse = warm_reverse
        # 懒加载地图：summary 只按 manifest 哈希标注"哪张图变了"（毫秒级），
        # GLB/destructibles 深比对推迟到用户展开该图的 maps/<id>.json 请求。
        self.lazy_maps = lazy_maps
        self.lock = Lock()
        self.results: OrderedDict = OrderedDict()
        self.map_results: OrderedDict = OrderedDict()
        self.inflight: dict[tuple, Future] = {}

    def snapshot(self, catalog: dict, dataset: str, release: str) -> tuple[pathlib.Path, dict]:
        entry = catalog.get(dataset)
        if entry is None or entry.get("status") not in {"active", "deprecated"}:
            raise RequestError(404, "Dataset is unavailable")
        if entry.get("release") != release:
            raise RequestError(409, "Dataset release changed. Reload the version catalog.")
        pack = (self.datasets / dataset).resolve()
        if not pack.is_relative_to(self.asset_root) or not pack.is_dir():
            raise RequestError(503, "Dataset is unavailable")
        version = load_version(pack)
        if (version["dataset_id"] != dataset or version["status"] == "revoked"
                or any(version[key] != entry.get(key) for key in ("release", "manifest_sha256", "content_digest"))):
            raise RequestError(409, "Dataset version does not match the catalog")
        return pack, version

    def _resolve_snapshots(self, source: str, source_release: str,
                           target: str, target_release: str) -> tuple[tuple, list]:
        if not DATASET_ID_RE.fullmatch(source) or not DATASET_ID_RE.fullmatch(target) or source == target:
            raise RequestError(400, "Choose two different dataset IDs")
        catalog = load_json(self.datasets.parent / "versions.json")
        if catalog.get("schema") != 1 or not isinstance(catalog.get("datasets"), list):
            raise RequestError(503, "Version catalog is unavailable")
        by_id = {entry["id"]: entry for entry in catalog["datasets"]}
        snapshots = [self.snapshot(by_id, source, source_release), self.snapshot(by_id, target, target_release)]
        key = tuple((v["dataset_id"], v["release"], v["manifest_sha256"]) for _, v in snapshots)
        return key, snapshots

    def compare(self, source: str, source_release: str, target: str, target_release: str) -> dict:
        key, snapshots = self._resolve_snapshots(source, source_release, target, target_release)
        with self.lock:
            if key in self.results:
                self.results.move_to_end(key)
                return self.results[key]
            existing = self.inflight.get(key)
            if existing is None:
                if len(self.inflight) >= self.max_inflight:
                    raise RequestError(503, "Comparison service is busy. Try again.")
                pending: Future = Future()
                self.inflight[key] = pending

        if existing is not None:
            return existing.result()
        result = self._run_compute(key, snapshots, pending)
        # 切换方向是同一个配对的反向请求（独立缓存键，冷计算同样是 4-15s）。
        # 正向算完的瞬间在后台用同一条真实计算路径把反向预热掉，用户交换方向时直接命中缓存。
        if self.warm_reverse:
            self._warm_reverse(snapshots)
        return result

    @staticmethod
    def _verify_manifests(snapshots: list) -> list[dict]:
        manifests = []
        for pack, version in snapshots:
            manifest = load_manifest(pack)
            if (manifest_sha256(pack) != version["manifest_sha256"]
                    or content_digest(pack, manifest) != version["content_digest"]):
                raise RequestError(409, "Dataset manifest does not match the catalog")
            manifests.append(manifest)
        return manifests

    def map_resource(self, source: str, source_release: str,
                     target: str, target_release: str, map_id: int) -> dict:
        key, snapshots = self._resolve_snapshots(source, source_release, target, target_release)
        detail_key = (*key, "map", map_id)
        with self.lock:
            cached = self.map_results.get(detail_key)
            if cached is not None:
                self.map_results.move_to_end(detail_key)
                return cached
            pair = self.results.get(key)
            if pair is not None:
                detail = pair.get(f"maps/{map_id}.json")
                if detail is not None:
                    self.map_results[detail_key] = detail
                    return detail
            existing = self.inflight.get(detail_key)
            if existing is None:
                if len(self.inflight) >= self.max_inflight:
                    raise RequestError(503, "Comparison service is busy. Try again.")
                pending: Future = Future()
                self.inflight[detail_key] = pending

        if existing is not None:
            return existing.result()
        try:
            manifests = self._verify_manifests(snapshots)
            detail = map_detail(snapshots[0][0], snapshots[1][0], manifests[0], manifests[1], map_id)
            with self.lock:
                self.map_results[detail_key] = detail
                if len(self.map_results) > self.max_results:
                    self.map_results.popitem(last=False)
            pending.set_result(detail)
            return detail
        except MapNotInPair as error:
            pending.set_exception(error)
            raise RequestError(404, str(error)) from error
        except Exception as error:
            pending.set_exception(error)
            raise
        finally:
            with self.lock:
                self.inflight.pop(detail_key)

    def _run_compute(self, key: tuple, snapshots: list, pending: Future) -> dict:
        try:
            self._verify_manifests(snapshots)
            _, resources = compare_pair(snapshots[0][0], snapshots[1][0], lazy_maps=self.lazy_maps)
            with self.lock:
                self.results[key] = resources
                if len(self.results) > self.max_results:
                    self.results.popitem(last=False)
            pending.set_result(resources)
            return resources
        except Exception as error:
            pending.set_exception(error)
            raise
        finally:
            with self.lock:
                self.inflight.pop(key)

    def _warm_reverse(self, snapshots: list) -> None:
        reverse = list(reversed(snapshots))
        reverse_key = tuple((v["dataset_id"], v["release"], v["manifest_sha256"]) for _, v in reverse)
        with self.lock:
            if reverse_key in self.results or reverse_key in self.inflight:
                return
            # 预热是尽力而为：槽位被真实请求占满时直接放弃，绝不挤掉用户请求。
            if len(self.inflight) >= self.max_inflight:
                return
            pending: Future = Future()
            self.inflight[reverse_key] = pending

        def warm() -> None:
            try:
                self._run_compute(reverse_key, reverse, pending)
            except Exception:
                # 预热失败留给下一次真实请求按常规路径重算；future 已带异常，不吞并发等待者。
                pass

        threading.Thread(target=warm, name="compare-warm-reverse", daemon=True).start()


def handler_for(service: Comparisons):
    class Handler(BaseHTTPRequestHandler):
        timeout = 30

        def do_GET(self):
            try:
                path = urlsplit(self.path).path
                if path == "/healthz":
                    self.send_json(200, {"status": "ok"})
                    return
                match = ROUTE.fullmatch(path)
                if not match:
                    raise RequestError(404, "Comparison resource not found")
                *sides, resource = match.groups()
                map_match = re.fullmatch(r"maps/([0-9]+)\.json", resource)
                if map_match:
                    # 地图详情按需计算：懒加载模式下 summary 不含深比对，展开单张图时才算。
                    result = service.map_resource(*sides, int(map_match.group(1)))
                else:
                    result = service.compare(*sides).get(resource)
                    if result is None:
                        raise RequestError(404, "Comparison resource not found")
            except RequestError as error:
                self.send_json(error.status, {"error": str(error)})
            except (DiffError, ReleaseError, OSError, KeyError, TypeError, ValueError):
                logging.exception("Comparison failed")
                self.send_json(503, {"error": "Comparison data is unavailable"})
            else:
                self.send_json(200, result)

        def do_HEAD(self):
            self.do_GET()

        def send_json(self, status: int, data: dict):
            raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(raw)

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--datasets-root", type=pathlib.Path, default=pathlib.Path("release/datasets"))
    parser.add_argument("--asset-root", type=pathlib.Path, help="Allowed root for dataset link targets")
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8135)
    args = parser.parse_args()
    service = Comparisons(args.datasets_root, args.asset_root)
    with ThreadingHTTPServer((args.bind, args.port), handler_for(service)) as server:
        print(f"Version comparison listening on {args.bind}:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
