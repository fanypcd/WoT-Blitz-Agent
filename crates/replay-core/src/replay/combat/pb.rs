//! protobuf wire 解析助手与 type=8 方法信封解包（varint/字段遍历/hex/method_args）。
//! 战斗路径的规范实现（溢出/截断策略统一，见 docs/architecture-debt.md）；
//! 注意 src/wargaming/blitzkit.rs 仍有独立工具路径 varint 读取。

/// protobuf 最小遍历：varint / fixed64 / fixed32 / 定长子消息，返回 (field_no, wire_type, 内容偏移, 内容长)；
/// 格式不合法返回 None（fail-soft 调用方忽略）。
pub(crate) fn proto_fields(b: &[u8]) -> Option<Vec<(u32, u8, usize, usize)>> {
    let mut out = Vec::new();
    let mut o = 0usize;
    while o < b.len() {
        let tag = pb_varint(b, &mut o)?;
        let (no, wt) = ((tag >> 3) as u32, (tag & 7) as u8);
        let (start, len) = match wt {
            0 => {
                let start = o;
                pb_varint(b, &mut o)?;
                (start, o - start)
            }
            1 => (o, 8),
            5 => (o, 4),
            2 => {
                let l = usize::try_from(pb_varint(b, &mut o)?).ok()?;
                (o, l)
            }
            _ => return None,
        };
        let end = start.checked_add(len)?;
        if end > b.len() {
            return None;
        }
        out.push((no, wt, start, len));
        o = end;
    }
    Some(out)
}

/// protobuf 最小 varint 读取（u64 实体 ID 安全），返回 None = 流不合法或超 64 位。
pub(crate) fn pb_varint(b: &[u8], o: &mut usize) -> Option<u64> {
    let mut v = 0u64;
    let mut s = 0u32;
    loop {
        let x = *b.get(*o)?;
        *o += 1;
        v |= ((x & 0x7f) as u64) << s;
        if x & 0x80 == 0 {
            return Some(v);
        }
        s += 7;
        if s > 63 {
            return None;
        }
    }
}

/// protobuf 最小读取助手（wire=2 length-delimited 子消息；格式不合法返回 None）。
pub(crate) fn find_field(b: &[u8], want: u32) -> Option<&[u8]> {
    field_value(b, want).and_then(|(v, wire)| (wire == 2).then_some(v))
}

fn field_value(b: &[u8], want: u32) -> Option<(&[u8], u8)> {
    let mut i = 0usize;
    while i < b.len() {
        let tag = pb_varint(b, &mut i)?;
        let field = (tag >> 3) as u32;
        let wire = (tag & 7) as u8;
        match wire {
            0 => {
                let start = i;
                pb_varint(b, &mut i)?;
                if field == want {
                    return Some((&b[start..i], 0));
                }
            }
            1 => {
                let end = i.checked_add(8)?;
                if end > b.len() {
                    return None;
                }
                if field == want {
                    return Some((&b[i..end], 1));
                }
                i = end;
            }
            2 => {
                let len = usize::try_from(pb_varint(b, &mut i)?).ok()?;
                let end = i.checked_add(len)?;
                if end > b.len() {
                    return None;
                }
                if field == want {
                    return Some((&b[i..end], 2));
                }
                i = end;
            }
            5 => {
                let end = i.checked_add(4)?;
                if end > b.len() {
                    return None;
                }
                if field == want {
                    return Some((&b[i..end], 5));
                }
                i = end;
            }
            _ => return None,
        }
    }
    None
}

pub(crate) fn read_varint(b: &[u8], field: u32) -> Option<u64> {
    let (v, wire) = field_value(b, field)?;
    if wire != 0 {
        return None;
    }
    let mut o = 0usize;
    pb_varint(v, &mut o)
}

pub(crate) fn read_fixed64(b: &[u8], field: u32) -> Option<f64> {
    let (v, wire) = field_value(b, field)?;
    if wire != 1 || v.len() != 8 {
        return None;
    }
    Some(f64::from_le_bytes(v.try_into().ok()?))
}

/// protobuf `fixed32`（wire type 5）读成 f32。
pub(crate) fn read_fixed32(b: &[u8], field: u32) -> Option<f32> {
    let (v, wire) = field_value(b, field)?;
    if wire != 5 || v.len() != 4 {
        return None;
    }
    Some(f32::from_le_bytes(v.try_into().ok()?))
}

/// 收集一个 message 内所有 `field`（wire type 2）的长度前缀子消息。
/// 用于 repeated/map 条目；格式不合法时返回已解析的前缀，调用方按 fail-soft 处理。
pub(crate) fn len_fields(b: &[u8], want: u32) -> Vec<&[u8]> {
    let Some(fields) = proto_fields(b) else {
        return Vec::new();
    };
    fields
        .into_iter()
        .filter(|(no, wire, _, _)| *no == want && *wire == 2)
        .filter_map(|(_, _, start, len)| b.get(start..start + len))
        .collect()
}

/// type=8 实体方法包信封解包：`[eid: u32][method: u32][alen: u32][args: alen]`（checked_add 边界保护）。
#[inline]
pub(crate) fn method_envelope(kind: u32, p: &[u8]) -> Option<(u32, u32, &[u8])> {
    if kind != 8 || p.len() < 12 {
        return None;
    }
    let eid = u32::from_le_bytes(p[0..4].try_into().ok()?);
    let m = u32::from_le_bytes(p[4..8].try_into().ok()?);
    let alen = u32::from_le_bytes(p[8..12].try_into().ok()?) as usize;
    let end = 12usize.checked_add(alen)?;
    if end > p.len() {
        return None;
    }
    Some((eid, m, &p[12..end]))
}

/// type=8 指定方法号信封解包：强制 `kind == 8`、`m == method` 与 `12 + alen <= p.len()`。
#[inline]
pub(crate) fn method_args(kind: u32, p: &[u8], method: u32) -> Option<(u32, &[u8])> {
    let (eid, m, args) = method_envelope(kind, p)?;
    (m == method).then_some((eid, args))
}

pub(crate) fn encode_hex(bytes: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut out = String::with_capacity(bytes.len() * 2);
    for &b in bytes {
        out.push(HEX[(b >> 4) as usize] as char);
        out.push(HEX[(b & 0x0f) as usize] as char);
    }
    out
}

pub(crate) fn decode_hex(s: &str) -> Option<Vec<u8>> {
    if !s.len().is_multiple_of(2) {
        return None;
    }
    (0..s.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&s[i..i + 2], 16).ok())
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn field_value_reports_wire5_not_wire1() {
        // field 2, wire 5 (fixed32): tag = (2 << 3) | 5 = 0x15, 4 bytes payload
        let raw = [0x15u8, 0x01, 0x02, 0x03, 0x04];
        assert_eq!(field_value(&raw, 2), Some((&raw[1..5], 5)));
        assert_eq!(read_fixed64(&raw, 2), None);
    }

    #[test]
    fn overlong_varint_and_method_args_overflow_fail_closed() {
        // 11 字节全是 0x80，shift > 63 必须返回 None
        let bad = [0x08u8, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x01];
        assert_eq!(read_varint(&bad, 1), None);

        // alen = u32::MAX 在 32 位下 12 + alen 溢出，必须 fail-closed
        let mut env = Vec::new();
        env.extend_from_slice(&100u32.to_le_bytes());
        env.extend_from_slice(&0x10u32.to_le_bytes());
        env.extend_from_slice(&u32::MAX.to_le_bytes());
        assert_eq!(method_args(8, &env, 0x10), None);
        assert_eq!(method_args(7, &env, 0x10), None);
    }

    #[test]
    fn encode_decode_hex_roundtrip() {
        let bytes = [0x00u8, 0x0f, 0xa5, 0xff];
        let hex = encode_hex(&bytes);
        assert_eq!(hex, "000fa5ff");
        assert_eq!(decode_hex(&hex).as_deref(), Some(bytes.as_slice()));
    }
}
