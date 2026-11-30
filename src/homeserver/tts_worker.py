"""Synthesis worker: `python tts_worker.py VOICE.onnx OUT.mp3` with the text on stdin.

Runs in its own virtualenv (/opt/piper) that has piper-tts and lameenc, so those large and
GPL-licensed packages stay out of the app environment. Standard library only otherwise; the
app never imports this module.
"""

import sys
import wave
from importlib import import_module
from io import BytesIO

BIT_RATE_KBPS = 48
QUALITY = 2


def synthesize(text: str, voice_path: str, out_path: str) -> None:
    voice = import_module("piper").PiperVoice.load(voice_path)
    lameenc = import_module("lameenc")
    buffer = BytesIO()
    with wave.open(buffer, "wb") as writer:
        voice.synthesize_wav(text, writer)
    buffer.seek(0)
    with wave.open(buffer) as reader:
        rate, pcm = reader.getframerate(), reader.readframes(reader.getnframes())
    encoder = lameenc.Encoder()
    encoder.set_bit_rate(BIT_RATE_KBPS)
    encoder.set_in_sample_rate(rate)
    encoder.set_channels(1)
    encoder.set_quality(QUALITY)
    with open(out_path, "wb") as f:
        f.write(encoder.encode(pcm) + encoder.flush())


if __name__ == "__main__":
    synthesize(sys.stdin.read(), sys.argv[1], sys.argv[2])
