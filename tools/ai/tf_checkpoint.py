"""Reads the variables of a TensorFlow checkpoint (model.index and model.data-00000-of-00001) without TensorFlow.

The index is a LevelDB table: a footer names the index block, that names the data blocks, and those hold one
BundleEntryProto per variable with its type, shape, offset and length in the data file.
"""
import struct

import numpy as np

MAGIC = 0xDB4775248B80FB57
TYPES = {1: "<f4", 3: "<i4", 9: "<i8"}


def varint(data, at):
    value = shift = 0
    while True:
        byte = data[at]
        at += 1
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            return value, at
        shift += 7


def fields(data):
    """(number, value) of a protobuf message; nested messages come as bytes."""
    at = 0
    while at < len(data):
        key, at = varint(data, at)
        kind = key & 7
        if kind == 0:
            value, at = varint(data, at)
        elif kind == 2:
            size, at = varint(data, at)
            value, at = data[at:at + size], at + size
        elif kind in (1, 5):
            size = 8 if kind == 1 else 4
            value, at = data[at:at + size], at + size
        else:
            raise ValueError(f"checkpoint: field kind {kind}")
        yield key >> 3, value


def block(data, handle):
    """(key, value) of a table block."""
    offset, at = varint(handle, 0)
    size, _ = varint(handle, at)
    if data[offset + size] != 0:
        raise ValueError("checkpoint: compressed index")
    body = data[offset:offset + size]
    end = len(body) - 4 - 4 * struct.unpack("<I", body[-4:])[0]
    at, key = 0, b""
    while at < end:
        shared, at = varint(body, at)
        fresh, at = varint(body, at)
        length, at = varint(body, at)
        key = key[:shared] + body[at:at + fresh]
        at += fresh
        yield key, body[at:at + length]
        at += length


def read(index, data):
    """{name: array} of the float and integer variables."""
    footer = index[-48:]
    if len(footer) != 48 or struct.unpack("<Q", footer[-8:])[0] != MAGIC:
        raise ValueError("checkpoint: not an index file")
    _, at = varint(footer, 0)
    _, at = varint(footer, at)
    variables = {}
    for _, handle in block(index, footer[at:]):
        for key, value in block(index, handle):
            if not key:
                continue
            entry = dict(fields(value))
            dtype = TYPES.get(entry.get(1))
            if not dtype:
                continue
            shape = [dict(fields(dim)).get(1, 0) for number, dim in fields(entry.get(2, b"")) if number == 2]
            offset, size = entry.get(4, 0), entry.get(5, 0)
            variables[key.decode()] = np.frombuffer(data[offset:offset + size], dtype).reshape(shape)
    return variables
