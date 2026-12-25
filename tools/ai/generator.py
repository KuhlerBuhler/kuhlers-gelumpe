"""Makes a sample from a description with Stable Audio 3, on the Mac's graphics unit through MLX or on the processor
through LiteRT. The networks are Stability's own source files from the stable-audio-3 repository (MIT), loaded together
with the weights; this file only runs them one after the other: text encoder, eight sampling steps, decoder.
"""
import math
import os
import sys
from importlib import import_module

import numpy as np

RATE = 44100
PER_LATENT = 4096
STEPS = 8
TOKENS = 256
# Shares of the loudest value: 50 dB and 60 dB below it. The decoder leaves a trace of up to -61 dB in the first
# milliseconds, which must not count as the start of the sound.
START_LEVEL = 10 ** (-50 / 20)
END_LEVEL = 10 ** (-60 / 20)


def module(path):
    """One of Stability's source files as a module."""
    folder, name = os.path.split(path)
    if folder not in sys.path:
        sys.path.append(folder)
    return import_module(os.path.splitext(name)[0])


def with_mlx(files, prompt, seconds, seed, threads, progress):
    import gc

    import mlx.core as mx

    def free():
        gc.collect()
        mx.clear_cache()

    pipeline = module(files["pipeline"])
    length = max(1, math.ceil(seconds * RATE / PER_LATENT))
    half = mx.float16
    encoder = module(files["encoder"]).T5Gemma.from_npz(files["t5"])
    embeds, mask = encoder.encode([prompt], max_len=TOKENS)
    mx.eval(embeds, mask)
    del encoder
    free()
    progress(0.15)
    padding, embedder = pipeline.load_conditioner_from_npz(files["dit"], prefix="cond.")
    seconds_embed = embedder(seconds).astype(half)
    cross = mx.concatenate([pipeline.apply_prompt_padding(embeds.astype(half), mask, padding.astype(half)), seconds_embed], axis=1)
    overall = seconds_embed[:, 0, :]
    network = module(files["sampler"]).load_dit(files["dit"], T_lat=length, dtype=half)
    progress(0.3)
    noise = mx.random.normal((1, 256, length), dtype=half, key=mx.random.key(seed))
    latents = pipeline.sample_flow_pingpong(
        lambda x, t: network(x, t, cross, overall, local_add_cond=None), noise,
        pipeline.build_pingpong_schedule(STEPS, sigma_max=1.0, use_logsnr_shift=True),
        seed=seed + 1, on_step=lambda step, total: progress(0.3 + 0.5 * step / total))
    mx.eval(latents)
    del network
    free()
    same = module(files["decoder"])
    decoder = same.load_model(weights_path=files["same"], dtype=mx.float32, compile_=False)
    chunk, overlap = (8, 2) if "same_s" in files["same"] else (128, 8)
    latents = latents.astype(mx.float32)
    # The decoder takes an even number of latents; an odd length gets one more and loses it again below.
    if length % 2:
        latents = mx.concatenate([latents, latents[..., -1:]], axis=-1)
    if latents.shape[-1] > chunk + 2 * overlap:
        patches = same.decode_chunked(decoder, latents, chunk, overlap)
    else:
        patches = decoder(latents)
    return np.array(pipeline.patched_decode(patches, patch_size=256, channels=2))[0]


def with_litert(files, prompt, seconds, seed, threads, progress):
    from ai_edge_litert.interpreter import Interpreter

    pipeline = module(files["pipeline"])
    length = max(1, math.ceil(seconds * RATE / PER_LATENT))
    ids, mask = pipeline.Tokenizer(files["tokenizer"])(prompt)
    encoder = pipeline.T5GemmaTFLite(files["t5"], threads)
    hidden = encoder(ids, mask)
    del encoder
    progress(0.2)
    network = Interpreter(model_path=files["dit"], num_threads=threads)
    # The inputs carry no names of their own, only shapes: two of one number, the time before the seconds.
    inputs = network.get_input_details()

    def find(fits):
        return next(each["index"] for each in inputs if fits(list(each["shape"])))

    noisy = find(lambda shape: len(shape) == 3 and shape[1] == 256 and shape[2] != 768)
    extra = find(lambda shape: len(shape) == 3 and shape[1] == 257)
    text = find(lambda shape: len(shape) == 3 and shape[2] == 768)
    words = find(lambda shape: len(shape) == 2)
    time, duration = (each["index"] for each in sorted((each for each in inputs if len(each["shape"]) == 1), key=lambda each: each["name"]))
    for index, shape in ((noisy, [1, 256, length]), (extra, [1, 257, length]), (text, [1, TOKENS, 768]), (words, [1, TOKENS]), (time, [1]), (duration, [1])):
        network.resize_tensor_input(index, shape, strict=False)
    network.allocate_tensors()
    output = network.get_output_details()[0]["index"]
    # Inputs keep their values between the steps.
    network.set_tensor(extra, np.zeros((1, 257, length), np.float32))
    network.set_tensor(text, hidden.astype(np.float32))
    network.set_tensor(words, mask.astype(np.float32))
    network.set_tensor(duration, np.array([seconds], np.float32))
    progress(0.3)

    def velocity(x, at, *_):
        network.set_tensor(noisy, x.astype(np.float32))
        network.set_tensor(time, np.array([at], np.float32))
        network.invoke()
        return network.get_tensor(output).copy()

    start, noise = pipeline.make_noise(length, STEPS, seed)
    latents = pipeline.sample(velocity, start, noise, pipeline.build_pingpong_schedule(STEPS), None, None,
                              on_step=lambda step, total: progress(0.3 + 0.5 * step / total))
    del network
    small = "same-s" in files["same"].replace(os.sep, "/")
    decoder = module(files["decoder"]).RungDecoder(files["same"], threads=threads, trim=16 if small else 12, weight_cache_path=None)
    if small and length % 2:
        latents = np.concatenate([latents, latents[:, :, -1:]], axis=2)
    return decoder.decode(latents)[0]


def without_silence(audio):
    """The sound [channels, frames] without the silence before and after it."""
    level = np.abs(audio).max(axis=0)
    peak = level.max()
    if not peak:
        return audio
    start = np.argmax(level > peak * START_LEVEL)
    end = np.flatnonzero(level > peak * END_LEVEL)[-1] + 1
    return audio[:, start:end]


def run(job, progress, write_wav):
    seconds, seed = float(job["seconds"]), int(job["seed"])
    make = with_mlx if job["engine"] == "mlx" else with_litert
    audio = make(job["files"], job["prompt"], seconds, seed, job["threads"], progress)[:, :round(seconds * RATE)]
    if not np.isfinite(audio).all():
        raise ValueError("the model returned no sound")
    audio = without_silence(audio)
    peak = float(np.abs(audio).max())
    write_wav(os.path.join(job["out"], "sound.wav"), [np.rint(audio.T * (32767 / max(peak, 1)))])
    return {"seconds": audio.shape[1] / RATE}
