#!/usr/bin/env python3
"""通用远程 ZIP64 HTTP Range 读取器（只读 central directory 与按需成员，不下载整包）。"""
from __future__ import annotations

import http.client
import struct
import time
import urllib.error
import urllib.request
import zlib

CHUNK = 1 << 20

ZIP_LOCAL_SIG = 0x04034B50
ZIP_EOCD_SIG = 0x06054B50
ZIP64_EOCD_LOCATOR_SIG = 0x07064B50
ZIP64_EOCD_SIG = 0x06064B50


class RangeReader:
    """ZIP 成员随机读取：按需 `Range` 请求字节区间，聚合小请求降低往返次数。"""

    def __init__(self, url: str) -> None:
        self.url = url
        req = urllib.request.Request(url, method="HEAD")
        with urllib.request.urlopen(req, timeout=60) as resp:
            if resp.status != 200:
                raise RuntimeError(f"HEAD {resp.status}")
            length = resp.headers.get("Content-Length")
            ranges = (resp.headers.get("Accept-Ranges") or "").lower()
            if not length or "bytes" not in ranges:
                raise RuntimeError("server does not advertise Content-Length + Accept-Ranges")
            self.length = int(length)
        self._fetched = 0

    def fetch(self, start: int, end: int) -> bytes:
        """闭开区间 [start, end)。CDN 偶发 503/429/超时：指数退避重试。"""
        if start < 0 or end > self.length or start >= end:
            raise RuntimeError(f"bad range [{start}, {end}) of {self.length}")

        last_error: Exception | None = None
        for attempt in range(6):
            if attempt:
                time.sleep(min(2 ** attempt, 30))
            req = urllib.request.Request(self.url, headers={"Range": f"bytes={start}-{end - 1}"})
            try:
                with urllib.request.urlopen(req, timeout=120) as resp:
                    if resp.status not in (200, 206):
                        raise RuntimeError(f"range GET {resp.status}")
                    data = resp.read()
            except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError,
                    http.client.IncompleteRead, ConnectionError, OSError) as exc:
                status = getattr(exc, "code", None)
                if isinstance(exc, urllib.error.HTTPError) and status not in (503, 429, 500, 502):
                    raise
                last_error = exc
                continue
            self._fetched += len(data)
            if len(data) != end - start:
                raise RuntimeError(f"short read: {len(data)} != {end - start}")
            return data
        raise RuntimeError(f"range GET [{start}, {end}) failed after retries: {last_error}")

    def fetch_chunks(self, start: int, end: int) -> bytes:
        parts = []
        pos = start
        while pos < end:
            stop = min(pos + CHUNK, end)
            parts.append(self.fetch(pos, stop))
            pos = stop
        return b"".join(parts)


def find_eocd(reader: RangeReader) -> tuple[int, int, int]:
    """返回 (central_dir_offset, central_dir_size, total_entries)，处理 ZIP64。"""
    tail_size = min(reader.length, 1 << 20)
    tail = reader.fetch(reader.length - tail_size, reader.length)
    eocd_pos = tail.rfind(struct.pack("<I", ZIP_EOCD_SIG))
    if eocd_pos < 0:
        raise RuntimeError("EOCD not found")
    (_sig, _disk, _cd_disk, _entries_here, _total, cd_size, cd_offset, _comment) = struct.unpack(
        "<IHHHHIIH", tail[eocd_pos:eocd_pos + 22])
    # ZIP64：EOCD 字段全 0xFF 时经 locator 找 ZIP64 EOCD。
    if cd_offset == 0xFFFFFFFF or cd_size == 0xFFFFFFFF or _total == 0xFFFF:
        loc_pos = tail.rfind(struct.pack("<I", ZIP64_EOCD_LOCATOR_SIG), 0, eocd_pos)
        if loc_pos < 0:
            raise RuntimeError("ZIP64 EOCD locator not found")
        (z64_eocd_offset,) = struct.unpack("<Q", tail[loc_pos + 8:loc_pos + 16])
        head = reader.fetch(z64_eocd_offset, z64_eocd_offset + 56)
        if struct.unpack("<I", head[:4])[0] != ZIP64_EOCD_SIG:
            raise RuntimeError("ZIP64 EOCD signature mismatch")
        _total, cd_size, cd_offset = struct.unpack("<QQQ", head[32:56])
    return cd_offset, cd_size, _total


def parse_central_directory(reader: RangeReader, cd_offset: int, cd_size: int,
                            with_meta: bool = False) -> dict[str, tuple[int, ...]]:
    """central directory → {name: (local_header_offset, compressed_size)}。

    `with_meta=True` 时返回 `(local_header_offset, compressed_size, crc32, uncompressed_size)`，
    供全量版本差异计划使用（只读 central directory，不下载成员）。

    ZIP64 extra field (id 0x0001) 按 central entry 的字段落位补齐
    （未压缩大小 / 压缩大小 / local header offset 依序只放 0xFFFFFFFF 的项）。
    """
    blob = reader.fetch_chunks(cd_offset, cd_offset + cd_size)
    entries: dict[str, tuple[int, ...]] = {}
    pos = 0
    sig = struct.pack("<I", 0x02014B50)
    while pos + 46 <= len(blob):
        if blob[pos:pos + 4] != sig:
            raise RuntimeError(f"central directory signature mismatch at {pos}")
        # 头部布局（46B）：sig(4) ver_made(2) ver_need(2) flags(2) method(2) time(2)
        # date(2) crc(4) comp(4) uncomp(4) name_len(2) extra_len(2) comment_len(2)
        # disk_start(2) int_attr(2) ext_attr(4) local_offset(4)。
        (_ver_made, _ver_need, _flags, _method, _mtime, _mdate,
         crc, comp_size, uncomp_size, name_len, extra_len, comment_len,
         _disk_start, _int_attr, _ext_attr, local_offset) = struct.unpack(
            "<6H3I5H2I", blob[pos + 4:pos + 46])
        name = blob[pos + 46:pos + 46 + name_len].decode("utf-8")
        extra = blob[pos + 46 + name_len:pos + 46 + name_len + extra_len]
        # ZIP64 extra (id 0x0001)：只按字段落位补 0xFFFFFFFF 的项，顺序
        # 未压缩大小 / 压缩大小 / local header offset（ZIP 规范 §4.5.3）。
        epos = 0
        while epos + 4 <= len(extra):
            eid, esz = struct.unpack("<HH", extra[epos:epos + 4])
            payload = extra[epos + 4:epos + 4 + esz]
            vpos = 0
            if eid == 0x0001:
                if uncomp_size == 0xFFFFFFFF and vpos + 8 <= len(payload):
                    uncomp_size = struct.unpack("<Q", payload[vpos:vpos + 8])[0]
                    vpos += 8
                if comp_size == 0xFFFFFFFF and vpos + 8 <= len(payload):
                    comp_size = struct.unpack("<Q", payload[vpos:vpos + 8])[0]
                    vpos += 8
                if local_offset == 0xFFFFFFFF and vpos + 8 <= len(payload):
                    local_offset = struct.unpack("<Q", payload[vpos:vpos + 8])[0]
                    vpos += 8
            epos += 4 + esz
        entries[name] = ((local_offset, comp_size, crc, uncomp_size)
                         if with_meta else (local_offset, comp_size))
        pos += 46 + name_len + extra_len + comment_len
    return entries


def read_member(reader: RangeReader, entries: dict[str, tuple[int, ...]], name: str) -> bytes:
    entry = entries[name]
    offset, comp_size = entry[0], entry[1]
    header = reader.fetch_chunks(offset, offset + 30)
    if struct.unpack("<I", header[:4])[0] != ZIP_LOCAL_SIG:
        raise RuntimeError(f"local header signature mismatch for {name}")
    name_len, extra_len = struct.unpack("<HH", header[26:30])
    data_start = offset + 30 + name_len + extra_len
    raw = reader.fetch_chunks(data_start, data_start + comp_size)
    method = struct.unpack("<H", header[8:10])[0]
    if method == 0:
        data = raw
    elif method == 8:
        data = zlib.decompress(raw, -15)
    else:
        raise RuntimeError(f"unsupported compression method {method} for {name}")
    return data
