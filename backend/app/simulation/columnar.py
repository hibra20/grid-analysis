"""Versioned, aligned numeric buffers for browser Typed Arrays; Arrow owns the input columns."""

import json
import struct

MEDIA_TYPE = 'application/vnd.gridlens.columns.v1'
MAGIC = b'GLC1'


def encode(meta, columns):
    """One final copy into the HTTP body. Validity bytes distinguish NULL from every float bit pattern."""
    import pyarrow as pa
    import pyarrow.compute as pc

    described, buffers = [], []
    kinds = {pa.float64(): 'f64', pa.int64(): 'i64', pa.int32(): 'i32', pa.uint8(): 'u8'}
    for name, column in columns.items():
        if isinstance(column, pa.ChunkedArray):
            column = column.combine_chunks()
        if column.type not in kinds:
            raise ValueError(f'Unsupported numeric column: {column.type}')
        width = column.type.bit_width // 8
        data = memoryview(column.buffers()[1])[column.offset*width:(column.offset+len(column))*width] if len(column) else b''
        validity = b''
        if column.null_count:
            validity = memoryview(pc.cast(pc.is_valid(column), pa.uint8()).buffers()[1])[:len(column)]
        described.append(dict(name=name, type=kinds[column.type], length=len(column), bytes=len(data), validity_bytes=len(validity)))
        buffers.extend((data, b'\0'*(-len(data)%8), validity, b'\0'*(-len(validity)%8)))
    header = json.dumps(dict(version=1, meta=meta, columns=described), ensure_ascii=False,
                        allow_nan=False, separators=(',', ':')).encode()
    return b''.join((MAGIC, struct.pack('<I', len(header)), header, b'\0'*(-(8+len(header))%8), *buffers))
