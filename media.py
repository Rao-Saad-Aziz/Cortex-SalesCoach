import json
import math
import os
import subprocess
import wave
from functools import lru_cache
from uuid import uuid4
from analysis_engine import Recoverable

MODEL = "openai/whisper-large-v3-turbo"
# Restrict demuxers and protocols so uploaded playlists cannot reference other files.
FORMATS = "wav,mp3,flac,ogg,mov,matroska,webm,aac"
INPUT = ["-protocol_whitelist", "file", "-format_whitelist", FORMATS]


def run(args, timeout):
    try:
        return subprocess.run(
            args, capture_output=True, check=True, timeout=timeout
        ).stdout
    except (subprocess.SubprocessError, OSError):
        raise Recoverable(
            "Audio could not be decoded. Check FFmpeg and upload a supported recording."
        ) from None


def inspect_audio(path):
    raw = run(
        [
            "ffprobe",
            "-v",
            "error",
            *INPUT,
            "-select_streams",
            "a:0",
            "-show_entries",
            "format=duration:stream=channels",
            "-of",
            "json",
            str(path),
        ],
        20,
    )
    try:
        data = json.loads(raw)
        seconds = float(data["format"]["duration"])
        channels = int(data["streams"][0]["channels"])
        if (
            not math.isfinite(seconds)
            or not 0 < seconds <= int(os.getenv("MAX_MINUTES", "30")) * 60
            or channels not in (1, 2)
        ):
            raise ValueError
    except (ValueError, KeyError, IndexError):
        raise Recoverable(
            "Use mono or stereo audio within the duration limit."
        ) from None
    return seconds, channels


def decode(source, target):
    run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            *INPUT,
            "-i",
            str(source),
            "-map",
            "0:a:0",
            "-map_metadata",
            "-1",
            "-t",
            str(int(os.getenv("MAX_MINUTES", "30")) * 60 + 1),
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            "-y",
            str(target),
        ],
        180,
    )
    return inspect_audio(target)


@lru_cache
def recognizer():
    try:
        import torch
        from transformers import pipeline

        if os.getenv("TRANSCRIPTION_MODEL", MODEL) != MODEL:
            raise Recoverable(
                "Set TRANSCRIPTION_MODEL to openai/whisper-large-v3-turbo."
            )
        gpu = torch.cuda.is_available()
        if not gpu:
            torch.set_num_threads(min(4, torch.get_num_threads()))
        return pipeline(
            "automatic-speech-recognition",
            model=MODEL,
            device=0 if gpu else -1,
            dtype=torch.float16 if gpu else torch.float32,
        )
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        raise Recoverable(
            "Whisper could not load. Install requirements-asr.txt and check the Hugging Face cache and connection."
        ) from exc


def transcribe(path, mapping):
    import numpy as np

    turns = []
    with wave.open(str(path)) as wav:
        rate, count = wav.getframerate(), wav.getnchannels()
        frames = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2").reshape(
            -1, count
        )
    streams = (
        [(frames.mean(axis=1), "unknown")]
        if mapping == "mixed"
        else [
            (
                frames[:, i],
                "rep" if i == (0 if mapping == "left" else 1) else "customer",
            )
            for i in range(count)
        ]
    )
    for samples, role in streams:
        signal = samples.astype("float32") / 32768
        if not np.any(signal):
            continue
        result = recognizer()(
            signal,
            return_timestamps=True,
            chunk_length_s=30,
            stride_length_s=(4, 4),
            generate_kwargs={"language": "english", "task": "transcribe"},
        )
        duration = len(samples) / rate
        for chunk in result["chunks"]:
            start, end = chunk["timestamp"]
            if start is None:
                continue
            end = min(duration, end if end is not None else duration)
            text = chunk["text"].strip()
            if (
                text
                and end > start
                and np.any(signal[int(start * rate) : int(end * rate)])
            ):
                turns.append(
                    dict(id=uuid4().hex, role=role, start=start, end=end, text=text)
                )
    if not turns:
        raise Recoverable("No speech detected. Check the audio before retrying.")
    return sorted(turns, key=lambda t: (t["start"], t["end"]))
