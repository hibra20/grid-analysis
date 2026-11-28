//! Response encodings, byte-compatible with the Python backend: JSON {meta, columns} and the binary form
//! GLB1 | u32 header length | JSON header | padding to 8 | column buffers, each padded to 8.

use serde::ser::{SerializeMap, Serializer};
use serde::Serialize;
use serde_json::{json, Value};

use crate::data::Col;

impl Serialize for Col {
    fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        match self {
            // serde_json writes NaN as null, the NULL of the data.
            Col::F64(v) => v.serialize(serializer),
            Col::I32(v) => v.serialize(serializer),
            Col::I64(v) => v.serialize(serializer),
            Col::Str(v) => v.serialize(serializer),
        }
    }
}

struct Columns<'a>(&'a [(&'static str, Col)]);

impl Serialize for Columns<'_> {
    fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        let mut map = serializer.serialize_map(Some(self.0.len()))?;
        for (name, column) in self.0 {
            map.serialize_entry(name, column)?;
        }
        map.end()
    }
}

#[derive(Serialize)]
struct Document<'a> {
    meta: &'a Value,
    columns: Columns<'a>,
}

pub fn json(meta: &Value, columns: &[(&'static str, Col)]) -> serde_json::Result<Vec<u8>> {
    serde_json::to_vec(&Document { meta, columns: Columns(columns) })
}

fn little_endian<T: Copy, const N: usize>(values: &[T], bytes: fn(T) -> [u8; N]) -> Vec<u8> {
    let mut out = vec![0u8; values.len() * N];
    for (chunk, value) in out.chunks_exact_mut(N).zip(values) {
        chunk.copy_from_slice(&bytes(*value));
    }
    out
}

pub fn binary(meta: &Value, columns: &[(&'static str, Col)]) -> serde_json::Result<Vec<u8>> {
    let mut buffers = Vec::with_capacity(columns.len());
    let mut described = Vec::with_capacity(columns.len());
    for (name, column) in columns {
        let (kind, raw) = match column {
            Col::F64(v) => ("f64", little_endian(v, f64::to_le_bytes)),
            Col::I32(v) => ("i32", little_endian(v, i32::to_le_bytes)),
            Col::I64(v) => ("i64", little_endian(v, i64::to_le_bytes)),
            Col::Str(v) => ("str", serde_json::to_vec(v)?),
        };
        described.push(json!({ "name": name, "type": kind, "length": column.len(), "bytes": raw.len() }));
        buffers.push(raw);
    }
    let header = serde_json::to_vec(&json!({ "meta": meta, "columns": described }))?;
    let size = 16 + header.len() + buffers.iter().map(|b| b.len() + 8).sum::<usize>();
    let mut out = Vec::with_capacity(size);
    out.extend_from_slice(b"GLB1");
    out.extend_from_slice(&(header.len() as u32).to_le_bytes());
    out.extend_from_slice(&header);
    out.resize(out.len().next_multiple_of(8), 0);
    for raw in buffers {
        out.extend_from_slice(&raw);
        out.resize(out.len().next_multiple_of(8), 0);
    }
    Ok(out)
}
