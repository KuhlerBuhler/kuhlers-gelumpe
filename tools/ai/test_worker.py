"""The parts of the worker that need no model: the checkpoint reader, the ONNX writer, the frames and the silence.
test/ai-worker.test.mjs runs them.
"""
import inspect
import json
import os
import re
import struct
import unittest

import numpy as np

import generator
import onnx_file
import splitter
import tf_checkpoint


def table(entries):
    """A LevelDB block with every key written out."""
    body = b"".join(b"\0" + onnx_file.varint(len(key)) + onnx_file.varint(len(value)) + key + value for key, value in entries)
    return body + struct.pack("<II", 0, 1)


def checkpoint(variables):
    """The index and data file of a checkpoint; after each block come its kind (0, plain) and a sum nobody reads."""
    data, entries = b"", [(b"", b"\x08\x01")]
    for name, values in sorted(variables.items()):
        shape = b"".join(onnx_file.data(2, onnx_file.number(1, size)) for size in values.shape)
        entries.append((name.encode(), onnx_file.number(1, 1) + onnx_file.data(2, shape) + onnx_file.number(4, len(data))
                        + onnx_file.number(5, values.nbytes)))
        data += values.astype("<f4").tobytes()
    first = table(entries)
    second = table([(b"z", onnx_file.varint(0) + onnx_file.varint(len(first)))])
    footer = b"\0\0" + onnx_file.varint(len(first) + 5) + onnx_file.varint(len(second))
    return first + bytes(5) + second + bytes(5) + footer.ljust(40, b"\0") + struct.pack("<Q", tf_checkpoint.MAGIC), data


class Checkpoint(unittest.TestCase):
    def test_variables_come_back_with_name_and_shape(self):
        wanted = {"conv2d/kernel": np.arange(24, dtype=np.float32).reshape(2, 3, 4), "conv2d/bias": np.ones(200, np.float32)}
        found = tf_checkpoint.read(*checkpoint(wanted))
        self.assertEqual(set(found), set(wanted))
        for name, values in wanted.items():
            np.testing.assert_array_equal(found[name], values)

    def test_another_file_is_refused(self):
        with self.assertRaises(ValueError):
            tf_checkpoint.read(b"x" * 100, b"")


class Networks(unittest.TestCase):
    def variables(self, count):
        """Every variable of a checkpoint in the shapes of Spleeter's U-Net."""
        out, down, up = {}, [2, 16, 32, 64, 128, 256, 512], [256, 128, 64, 32, 16, 1]

        def add(layer, at, **parts):
            for part, shape in parts.items():
                out[f"{layer}{f'_{at}' if at else ''}/{part}"] = np.zeros(shape)

        for stem in range(count):
            for level in range(6):
                add("conv2d", stem * 7 + level, kernel=(5, 5, down[level], down[level + 1]), bias=down[level + 1])
                came = 512 if level == 0 else up[level - 1] * 2
                add("conv2d_transpose", stem * 6 + level, kernel=(5, 5, up[level], came), bias=up[level])
            add("conv2d", stem * 7 + 6, kernel=(4, 4, 1, 2), bias=2)
            for at, size in enumerate(down[1:] + up):
                add("batch_normalization", stem * 12 + at, gamma=size, beta=size, moving_mean=size, moving_variance=size)
        return out

    def test_the_file_holds_the_whole_network(self):
        variables = self.variables(2)
        for index in range(2):
            model = dict(tf_checkpoint.fields(splitter.unet(variables, index, elu=False, logits=False)))
            kinds = [dict(tf_checkpoint.fields(value))[4].decode() for number, value in tf_checkpoint.fields(model[7]) if number == 1]
            for kind, times in {"Conv": 7, "ConvTranspose": 6, "BatchNormalization": 11, "Concat": 5}.items():
                self.assertEqual(kinds.count(kind), times, kind)
            self.assertEqual(kinds[-2:], ["Sigmoid", "Mul"])


class Frames(unittest.TestCase):
    def split(self, samples, predict, count=2, softmax=False):
        steps = []
        song = np.random.default_rng(1).normal(0, 0.2, (samples, 2)).astype(np.float32)
        pieces = list(splitter.separate(song, predict, count, softmax, steps.append))
        self.assertAlmostEqual(steps[-1], 1)
        self.assertEqual(steps, sorted(steps))
        return song, np.concatenate(pieces, axis=1)

    def test_the_stems_add_up_to_the_song(self):
        for samples in (1000, 44100, splitter.FRAMES * splitter.STEP + 5000):
            song, stems = self.split(samples, lambda stem, mix: mix * (0.8 if stem else 0.3))
            self.assertEqual(stems.shape, (2, samples, 2))
            np.testing.assert_allclose(stems.sum(axis=0), song, atol=1e-3)

    def test_a_stem_the_network_does_not_hear_stays_silent(self):
        song, stems = self.split(30000, lambda stem, mix: mix * (1.0 if stem else 0.0))
        self.assertLess(np.abs(stems[0]).max(), 1e-3)
        np.testing.assert_allclose(stems[1], song, atol=1e-3)

    def test_the_five_stem_model_shares_by_softmax(self):
        _, stems = self.split(30000, lambda stem, mix: np.full_like(mix, 20.0 if stem == 3 else 0.0), 5, True)
        self.assertLess(np.abs(stems[0]).max(), 1e-3)
        self.assertGreater(np.abs(stems[3]).max(), 0.3)


class Downloads(unittest.TestCase):
    def test_every_file_the_generator_opens_is_loaded(self):
        listing = os.path.join(os.path.dirname(__file__), "../../data/ai-models.json")
        with open(listing, encoding="utf-8") as source:
            models = json.load(source)["models"]
        with open(os.path.join(os.path.dirname(__file__), "../../src-tauri/src/ai/generator.rs"), encoding="utf-8") as source:
            phone = source.read()
        makers = {
            "mlx": inspect.getsource(generator.with_mlx), "litert": inspect.getsource(generator.with_litert),
            "litert-app": phone,
        }
        variants = [each for model in models if model["tool"] == "samples" for each in model["variants"]]
        self.assertEqual({each["engine"] for each in variants}, set(makers))
        for each in variants:
            opened = set(re.findall(r'(?:files\[|file\()"(\w+)"[\])]', makers[each["engine"]]))
            self.assertTrue(opened, each["engine"])
            self.assertLessEqual(opened, set(each["files"]))


class Silence(unittest.TestCase):
    def test_a_sound_loses_the_silence_around_it(self):
        audio = np.zeros((2, 1000), np.float32)
        audio[1, 0] = 0.0008  # the trace the decoder leaves at the start, 62 dB below the sound
        audio[0, 300:600] = 1
        audio[1, 600:700] = 0.0015  # the end of a tail
        np.testing.assert_array_equal(generator.without_silence(audio), audio[:, 300:700])

    def test_a_silent_sound_stays_as_it_is(self):
        self.assertEqual(generator.without_silence(np.zeros((2, 100), np.float32)).shape, (2, 100))


if __name__ == "__main__":
    unittest.main()
