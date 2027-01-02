"""Writes an ONNX model file: just the parts of the format the Spleeter networks need, without the onnx package."""
import numpy as np

FLOAT, INT, INTS = 1, 2, 7


def varint(value):
    out = bytearray()
    while value > 0x7F:
        out.append(value & 0x7F | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


def number(field, value):
    return varint(field << 3) + varint(value)


def data(field, value):
    value = value.encode() if isinstance(value, str) else value
    return varint(field << 3 | 2) + varint(len(value)) + value


def attribute(name, value):
    if isinstance(value, float):
        return data(1, name) + varint(2 << 3 | 5) + np.float32(value).tobytes() + number(20, FLOAT)
    if isinstance(value, int):
        return data(1, name) + number(3, value) + number(20, INT)
    return data(1, name) + b"".join(number(8, each) for each in value) + number(20, INTS)


def tensor(name, values):
    values = np.ascontiguousarray(values, "<f4")
    return b"".join(number(1, size) for size in values.shape) + number(2, 1) + data(8, name) + data(9, values.tobytes())


def value_info(name, shape):
    dims = b"".join(data(1, number(1, size)) for size in shape)
    return data(1, name) + data(2, data(1, number(1, 1) + data(2, dims)))


class Graph:
    def __init__(self):
        self.nodes, self.tensors, self.count = [], [], 0

    def constant(self, values):
        name = f"w{len(self.tensors)}"
        self.tensors.append(tensor(name, values))
        return name

    def node(self, kind, *inputs, **attributes):
        self.count += 1
        output = f"n{self.count}"
        self.nodes.append(b"".join(data(1, each) for each in inputs) + data(2, output) + data(4, kind)
                          + b"".join(data(5, attribute(*each)) for each in attributes.items()))
        return output

    def model(self, inputs, output, shape):
        """The file's bytes: `inputs` as {name: shape}, one output with its shape."""
        graph = (b"".join(data(1, each) for each in self.nodes) + data(2, "spleeter")
                 + b"".join(data(5, each) for each in self.tensors)
                 + b"".join(data(11, value_info(*each)) for each in inputs.items()) + data(12, value_info(output, shape)))
        return number(1, 8) + data(2, "gelumpe") + data(7, graph) + data(8, data(1, "") + number(2, 15))
