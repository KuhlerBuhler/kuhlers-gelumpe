"""One job of the Stem Extractor or Sample Generator, started by the app (src-tauri/src/ai/job.rs) with the Python it loaded:

    python -I worker.py job.json

The job names the folder with the packages, the model's files, the input and the output folder. What happens is told as
one JSON object per line on stdout: {"progress": 0.4}, then {"done": {...}} or {"error": "memory", "detail": "..."}.
"""
import json
import os
import sys
import traceback
import wave
from importlib import import_module

TASKS = {"split": "splitter", "generate": "generator"}


def tell(**message):
    sys.__stdout__.write(json.dumps(message) + "\n")
    sys.__stdout__.flush()


def write_wav(path, chunks, rate=44100):
    """16 bit stereo from int16 arrays [frames, 2]."""
    with wave.open(path, "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(rate)
        for chunk in chunks:
            out.writeframes(chunk.astype("<i2").tobytes())


def main():
    with open(sys.argv[1], encoding="utf-8") as source:
        job = json.load(source)
    # A library that prints does not end up between the messages.
    sys.stdout = sys.stderr
    sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), job["site"]]
    try:
        run = import_module(TASKS[job["task"]]).run
        tell(done=run(job, lambda share: tell(progress=round(float(share), 4)), write_wav))
    except MemoryError as error:
        tell(error="memory", detail=str(error))
        return 1
    except Exception as error:
        traceback.print_exc()
        text = f"{type(error).__name__}: {error}"
        out_of_memory = any(word in text.lower() for word in ("out of memory", "bad_alloc", "failed to allocate", "insufficient memory"))
        tell(error="memory" if out_of_memory else "failed", detail=text[:600])
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
