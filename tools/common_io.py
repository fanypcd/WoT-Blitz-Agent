#!/usr/bin/env python3
"""标准库级公共 IO 原语（兼容 `python -X utf8 -I` 与所有独立工具脚本）。"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import tempfile
import threading
from typing import Any, Iterator

GLB_MAGIC = b"glTF"
GLB_JSON_CHUNK = b"JSON"


def sha256_file(path: Path) -> str:
    """分块计算文件 SHA-256 十六进制摘要。"""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """同目录带 PID/线程号临时文件 + os.replace 原子写入（绝不截断硬链接共享 inode）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}-{threading.get_ident()}")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    except BaseException:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
        raise


def atomic_write_json(
    path: Path,
    data: Any,
    *,
    indent: int | None = 2,
    trailing_newline: bool = False,
    separators: tuple[str, str] | None = None,
    sort_keys: bool = False,
) -> None:
    """原子写出 UTF-8 JSON 文件。"""
    text = json.dumps(
        data,
        ensure_ascii=False,
        indent=indent,
        separators=separators,
        sort_keys=sort_keys,
    )
    if trailing_newline:
        text += "\n"
    atomic_write_bytes(path, text.encode("utf-8"))


def write_status(path: Path, payload: dict) -> None:
    """原子更新状态 JSON：传入 `.json` 文件路径则直接写入，传入目录则写 `<dir>/_export_status.json`。"""
    target = path if path.suffix == ".json" else path / "_export_status.json"
    atomic_write_json(target, payload, indent=2)


@contextmanager
def atomic_output_dir(out: Path, *, subdir: str = "output") -> Iterator[Path]:
    """在同父目录临时目录中暂存输出，成功退出时原子重命名为 `out`。"""
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f".{out.name}-", dir=out.parent) as tmp:
        staging = Path(tmp) / subdir
        staging.mkdir()
        yield staging
        staging.rename(out)


def read_glb_json(path: Path) -> dict:
    """仅读取 GLB 20B 头与 JSON chunk（跳过 BIN chunk，避免整文件读入内存）。"""
    with path.open("rb") as fh:
        header = fh.read(20)
        if len(header) < 20 or header[:4] != GLB_MAGIC:
            raise ValueError(f"not a GLB file: {path}")
        total_len = int.from_bytes(header[8:12], "little")
        json_len = int.from_bytes(header[12:16], "little")
        if header[16:20] != GLB_JSON_CHUNK or 20 + json_len > total_len:
            raise ValueError(f"invalid GLB JSON chunk header: {path}")
        raw = fh.read(json_len)
        if len(raw) != json_len:
            raise ValueError(f"truncated GLB JSON chunk: {path}")
    return json.loads(raw.decode("utf-8"))
