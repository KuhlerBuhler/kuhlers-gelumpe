"""Splits a song into stems with Deezer's Spleeter models (MIT) on ONNX Runtime.

The published models are TensorFlow checkpoints. The first run writes each stem's network as an ONNX file next to the
archive; the later ones use those files. The network is the U-Net of Spleeter's model/functions/unet.py, the frames and
masks follow its model/__init__.py. One difference: above 11 kHz, where the network does not look, each stem gets the
mean of its mask instead of silence (Spleeter's "average" extension).
"""
import os
import tarfile

import numpy as np

import onnx_file
import tf_checkpoint

RATE = 44100
FRAME, STEP = 4096, 1024
FRAMES, BINS = 512, 1024
EPSILON = 1e-10
# The order of the networks in each checkpoint; the first model uses other activations than the later two.
STEMS = {
    2: ["vocals", "accompaniment"],
    4: ["vocals", "drums", "bass", "other"],
    5: ["vocals", "piano", "drums", "bass", "other"],
}


def unet(variables, index, elu, logits):
    """The ONNX file of network `index`: magnitudes [1, 2, frames, bins] in, the stem's share of them (or its mask
    before the softmax) out."""
    graph = onnx_file.Graph()

    def weight(layer, position, part):
        return variables[f"{layer}{f'_{position}' if position else ''}/{part}"]

    def convolution(x, position, **attributes):
        kernel = graph.constant(weight("conv2d", index * 7 + position, "kernel").transpose(3, 2, 0, 1))
        return graph.node("Conv", x, kernel, graph.constant(weight("conv2d", index * 7 + position, "bias")), **attributes)

    def normalised(x, position):
        parts = [graph.constant(weight("batch_normalization", index * 12 + position, part))
                 for part in ("gamma", "beta", "moving_mean", "moving_variance")]
        return graph.node("BatchNormalization", x, *parts, epsilon=1e-3)

    skips, x = [], "mix"
    for level in range(6):
        convolved = convolution(x, level, strides=[2, 2], pads=[1, 1, 2, 2], kernel_shape=[5, 5])
        skips.append(convolved)
        if level < 5:
            x = normalised(convolved, level)
            x = graph.node("Elu", x, alpha=1.0) if elu else graph.node("LeakyRelu", x, alpha=0.2)
    x = skips.pop()
    for level in range(6):
        position = index * 6 + level
        kernel = graph.constant(weight("conv2d_transpose", position, "kernel").transpose(3, 2, 0, 1))
        x = graph.node("ConvTranspose", x, kernel, graph.constant(weight("conv2d_transpose", position, "bias")),
                       strides=[2, 2], pads=[1, 1, 2, 2], kernel_shape=[5, 5])
        x = graph.node("Elu", x, alpha=1.0) if elu else graph.node("Relu", x)
        x = normalised(x, 6 + level)
        if skips:
            x = graph.node("Concat", skips.pop(), x, axis=1)
    x = convolution(x, 6, dilations=[2, 2], pads=[3, 3, 3, 3], kernel_shape=[4, 4])
    if not logits:
        x = graph.node("Mul", graph.node("Sigmoid", x), "mix")
    shape = [1, 2, FRAMES, BINS]
    return graph.model({"mix": shape}, x, shape)


def networks(archive, count):
    """The paths of the stems' ONNX files, written from the archive the first time."""
    paths = [f"{archive}.{stem}.onnx" for stem in STEMS[count]]
    if all(map(os.path.exists, paths)):
        return paths
    parts = {}
    with tarfile.open(archive) as tar:
        for member in tar:
            name = os.path.basename(member.name)
            if member.isfile() and name in ("model.index", "model.data-00000-of-00001"):
                parts[name] = tar.extractfile(member).read()
    variables = tf_checkpoint.read(parts["model.index"], parts["model.data-00000-of-00001"])
    for index, path in enumerate(paths):
        with open(f"{path}.part", "wb") as out:
            out.write(unet(variables, index, elu=count > 2, logits=count == 5))
        os.replace(f"{path}.part", path)
    return paths


def shares(outputs, softmax):
    """What part of the mix belongs to each stem, [stems, 2, frames, FRAME / 2 + 1]."""
    if softmax:
        # Spleeter multiplies these with the mix, which cancels out below.
        outputs = np.exp(outputs - outputs.max(axis=0, keepdims=True))
    squares = outputs ** 2
    masks = (squares + EPSILON / len(squares)) / (squares.sum(axis=0, keepdims=True) + EPSILON)
    above = np.repeat(masks.mean(axis=-1, keepdims=True), FRAME // 2 + 1 - BINS, axis=-1)
    return np.concatenate([masks, above], axis=-1)


def separate(song, predict, count, softmax, progress):
    """Yields [stems, samples, 2] piece by piece for `song` [samples, 2]; `predict` runs one stem's network."""
    window = np.hanning(FRAME + 1)[:-1].astype(np.float32)
    padded_length = len(song) + FRAME
    total = -(-padded_length // STEP)
    tail = np.zeros((count, FRAME - STEP, 2), np.float32)
    skip, left = FRAME, len(song)
    for first in range(0, total, FRAMES):
        frames = min(FRAMES, total - first)
        # The song starts one frame late, so its first samples lie under a whole window.
        start = first * STEP - FRAME
        piece = np.zeros((frames * STEP + FRAME - STEP, 2), np.float32)
        part = song[max(start, 0):max(start + len(piece), 0)]
        offset = max(-start, 0)
        piece[offset:offset + len(part)] = part / 32768 if song.dtype == np.int16 else part
        at = np.arange(frames)[:, None] * STEP + np.arange(FRAME)
        spectrum = np.fft.rfft(piece[at] * window[None, :, None], axis=1).transpose(2, 0, 1).astype(np.complex64)
        mix = np.zeros((1, 2, FRAMES, BINS), np.float32)
        mix[0, :, :frames] = np.abs(spectrum[:, :, :BINS])
        outputs = []
        for stem in range(count):
            outputs.append(predict(stem, mix)[0, :, :frames])
            progress((first + frames * (stem + 1) / count) / total)
        waves = np.fft.irfft(shares(np.stack(outputs), softmax) * spectrum[None], FRAME, axis=-1).astype(np.float32)
        waves *= window * (2 / 3)
        sums = np.zeros((count, len(piece), 2), np.float32)
        sums[:, :FRAME - STEP] = tail
        for frame in range(frames):
            sums[:, frame * STEP:frame * STEP + FRAME] += waves[:, :, frame].transpose(0, 2, 1)
        ready, tail = sums[:, :frames * STEP], sums[:, frames * STEP:].copy()
        if first + frames == total:
            ready = sums
        ready = ready[:, skip:]
        skip = max(skip - frames * STEP, 0)
        ready = ready[:, :left]
        left -= ready.shape[1]
        if ready.shape[1]:
            yield ready


def run(job, progress, write_wav):
    import onnxruntime

    song = np.memmap(job["input"], "<i2", "r").reshape(-1, 2)
    count = len(job["stems"])
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = job["threads"]
    sessions = [onnxruntime.InferenceSession(path, options, providers=["CPUExecutionProvider"])
                for path in networks(job["files"]["model"], count)]
    raw = os.path.join(job["out"], "stems.raw")
    # The stems get one common gain, known only at the end, so their sum stays the song.
    stems = np.memmap(raw, np.float32, "w+", shape=(count, len(song), 2))
    peak = at = 0
    for piece in separate(song, lambda stem, mix: sessions[stem].run(None, {"mix": mix})[0], count, count == 5,
                          lambda share: progress(share * 0.96)):
        stems[:, at:at + piece.shape[1]] = piece
        peak = max(peak, float(np.abs(piece).max()))
        at += piece.shape[1]
    gain = 32767 / max(peak, 1)
    for index, name in enumerate(STEMS[count]):
        write_wav(os.path.join(job["out"], f"{name}.wav"),
                  (np.rint(stems[index, first:first + RATE * 10] * gain) for first in range(0, len(song), RATE * 10)))
        progress(0.96 + 0.04 * (index + 1) / count)
    del stems
    os.remove(raw)
    return {"stems": STEMS[count], "seconds": len(song) / RATE}
