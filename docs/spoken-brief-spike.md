# Spoken brief spike: Piper text-to-speech on the server (#716, part of #583)

Decision: **GO**, English voice `en_GB-alan-medium` as the default, MP3 via `lameenc` (pip wheel, no system packages).
Danish (`da_DK-talesyntese-medium`) is technically equivalent and stays a later option, see "Caveats".

Measured on 2026-11-30 on the dev host, which is the server: 4 cores, 7.1 GB RAM, Python 3.12 venv, CPU only, stack running (load average about 1.7 during runs). Each case was run twice; both runs are shown where they differ.

## Install (exact commands for the next issue)

Spike venv lives outside the project: `~/piper-spike/venv`.

```sh
uv venv ~/piper-spike/venv
uv pip install --python ~/piper-spike/venv/bin/python piper-tts lameenc   # piper-tts 1.8.0, lameenc 1.9.0
B=https://huggingface.co/rhasspy/piper-voices/resolve/main
curl -sSLO $B/en/en_GB/alan/medium/en_GB-alan-medium.onnx
curl -sSLO $B/en/en_GB/alan/medium/en_GB-alan-medium.onnx.json
curl -sSLO $B/da/da_DK/talesyntese/medium/da_DK-talesyntese-medium.onnx
curl -sSLO $B/da/da_DK/talesyntese/medium/da_DK-talesyntese-medium.onnx.json
```

Synthesis and encoding (the whole job, about 15 lines):

```python
import wave, lameenc
from piper import PiperVoice
v = PiperVoice.load("en_GB-alan-medium.onnx")
with wave.open("brief.wav", "wb") as w:
    v.synthesize_wav(text, w)
with wave.open("brief.wav") as w:
    sr, pcm = w.getframerate(), w.readframes(w.getnframes())
e = lameenc.Encoder(); e.set_bit_rate(48); e.set_in_sample_rate(sr)
e.set_channels(1); e.set_quality(2)
open("brief.mp3", "wb").write(e.encode(pcm) + e.flush())
```

Findings about tooling on this host:
- `python3 -m venv` fails (python3-venv not installed); `uv venv` works and is already the project's tool.
- Neither `ffmpeg`, `lame`, `sox` nor `opusenc` is installed. `lameenc` ships a bundled LAME in its wheel, so no apt or sudo is needed. In the hub image the same two pip packages work; `espeak-ng` data is bundled in the `piper-tts` wheel (no system espeak needed). The venv is 177 MB in total (onnxruntime, numpy and so on).
- Model download from huggingface.co works without authentication.

## Inputs

- `real`: today's actual `/brief` text (via the `get_daily_brief` tool), 187 characters. It is short because today there is little to say: `1 task due today. 1 C (high 1, low 0), overcast, wind 13 km/h. Today: Polen (all day), Læs. Power: cheapest 22:00-00:00.` The text was expanded by hand into speakable English (numbers, "22:00-00:00" to "between ten at night and midnight").
- `full`: a hand-written 587-character script in the shape the issue wants (greeting, weather, first meeting, cheapest hours, tasks, one library return, one birthday). This is the realistic length. The meeting, library and birthday items are invented because today's brief has none; the weather and power lines are real. A Danish phrasing of the same script (596 characters) was written by hand for the Danish voice.

## Numbers

| Case | Audio | CPU time | CPU s per audio s | Wall time | Wall s per audio s | MP3 (48 kbps mono) | Peak RSS |
|---|---|---|---|---|---|---|---|
| en_GB-alan, real brief | 14.6 s / 15.0 s | 3.67 s / 3.53 s | 0.25 / 0.24 | 1.92 s / 1.78 s | 0.13 / 0.12 | 88 KB / 90 KB | 295-298 MB |
| en_GB-alan, full script | 40.0 s / 39.9 s | 9.93 s / 9.54 s | 0.25 / 0.24 | 5.03 s / 4.82 s | 0.13 / 0.12 | 240 KB | 331-335 MB |
| da_DK-talesyntese, full Danish script | 33.4 s / 33.1 s | 8.38 s / 8.69 s | 0.25 / 0.26 | 4.31 s / 4.42 s | 0.13 / 0.13 | 200 KB / 199 KB | 316-321 MB |
| da_DK-talesyntese, English text (wrong language, only for timing) | 12.5 s | 3.41 s | 0.27 | 1.72 s | 0.14 | 75 KB | 250 MB |

- Speed: about **0.25 CPU-seconds per audio second**, spread over about two cores (wall is about 0.13 of audio length). A 90 second brief costs about 23 CPU seconds and about 12 seconds of wall time, once a day. Model load adds about 0.7 s.
- MP3 encoding with lameenc: 0.15 s for the 15 s clip, 0.4 s for the 40 s clip. Negligible. A 90 s brief at 48 kbps mono is about 540 KB; 14 days retained is under 8 MB. WAV is 1.4 MB per 33 s, so MP3 saves about 7x.
- Model size on disk: 63.2 MB per voice (`.onnx`) plus 5 KB of json. Both voices together are 126 MB. Only the chosen voice needs to be shipped.
- Peak RAM: about 335 MB for a whole process (interpreter, onnxruntime, model, audio buffers). Host had about 4.3 GB available at the time, so headroom is roughly 12x. The job is a short-lived process, not a resident service, so the memory is only held for about 10 seconds a day.

## Listening judgement

I (an automated agent) cannot listen to audio, so there is **no human or subjective quality judgement in this spike**. What can be said objectively: both voices produced intelligible-length, correctly timed audio (about 15 characters per second of speech, a normal reading pace); no errors or truncation from either model; the Danish voice phonemises `æ`, `ø`, `å` through its own espeak `da` voice without failures. The files are kept for the owner at `~/piper-spike/out/` (`full_en.mp3`, `full_da.mp3`, `real_en.mp3`) and the owner should listen to the two full ones before the next issue is built; if the Danish voice is clearly preferred, switching is a configuration change (the cost numbers are identical).

## Licence and ethics

- Piper (`piper-tts`, OHF-Voice/piper1-gpl) is GPL-3.0 software. Using it in a self-hosted private service is fine; it is not linked into redistributed binaries here. If the hub image is ever published, the GPL obligations need a look.
- `da_DK-talesyntese-medium` is fine-tuned from the US lessac voice, whose corpus is research and non-commercial; the issue's conclusion stands: private personal use only, never redistribute the audio or the model. The feed must therefore stay behind the read-only token (#678) and not be public.
- The English voice's licence was not verified from the model card (the card files are not at the expected path on huggingface); check the `en_GB-alan-medium` card on the huggingface page before the next issue ships it. Private use is the assumption either way.

## Caveats and recommendation

- The measured brief today is tiny. Plan the text pass for the real 60-90 s shape: that is about 15-25 CPU seconds, which is fine.
- The text pass (numbers, times, "C", "km/h", dates) is where most of the work is. Piper reads digits and units poorly if left raw, so it must expand them; this is the main part of the next issue.
- Language: the brief text is English today, so English is the default and needs no translation layer. Danish requires a second phrasing for every section; defer until the owner decides.
- Chosen: voice `en_GB-alan-medium`, encoder `lameenc` at 48 kbps mono, quality 2.
- Run the nightly job as a short-lived process (about 10 s, about 335 MB) at 06:30. No resident sidecar is needed.

## GO / NO-GO

**GO.** CPU cost is trivial (about 12 s wall for a 90 s brief), memory is about 335 MB for a few seconds a day, the MP3 is about half a megabyte, installation needs only pip wheels and a 63 MB model download. Remaining children of #583 stay open.
