"""Vercel audio normalization and Groq Whisper transcription."""

import io
import os
import wave
from uuid import uuid4

import httpx
from analysis_engine import Recoverable


def normalize(source, target, mapping):
    import av

    limit = int(os.getenv("MAX_MINUTES", "30")) * 60 * 16000
    try:
        with (
            av.open(
                source,
                options={
                    "protocol_whitelist": "file",
                    "format_whitelist": "wav,mp3,flac,ogg,mov,matroska,webm,aac",
                },
            ) as media,
            wave.open(target, "wb") as wav,
        ):
            count = media.streams.audio[0].channels
            if count not in (1, 2) or (count != 2 and mapping != "mixed"):
                raise Recoverable(
                    "Select mixed for mono or upload separate stereo channels."
                )
            layout = "mono" if mapping == "mixed" else "stereo"
            channels = 1 if layout == "mono" else 2
            converter = av.AudioResampler(format="s16", layout=layout, rate=16000)
            wav.setparams((channels, 2, 16000, 0, "NONE", ""))

            def write(frame):
                for part in converter.resample(frame):
                    wav.writeframesraw(
                        bytes(part.planes[0])[: part.samples * channels * 2]
                    )
                    if wav.tell() > limit:
                        raise Recoverable("Recording exceeds the duration limit.")

            for frame in media.decode(audio=0):
                write(frame)
            write(None)
            if not wav.tell():
                raise Recoverable("The recording is empty.")
            return wav.tell() / 16000
    except (OSError, ValueError, IndexError, av.error.FFmpegError):
        raise Recoverable(
            "Unable to decode this recording. Try a WAV or MP3 file."
        ) from None


def transcribe_groq(path, mapping):
    import array

    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise Recoverable(
            "Add GROQ_API_KEY to the Vercel production project, redeploy and retry."
        )
    turns = []
    with wave.open(str(path), "rb") as wav, httpx.Client(timeout=55) as client:
        channels = wav.getnchannels()
        while wav.tell() < wav.getnframes():
            offset = wav.tell() / 16000
            samples = array.array("h", wav.readframes(16000 * 600))
            for index in range(channels):
                track = samples[index::channels]
                if not any(track):
                    continue
                role = (
                    "unknown"
                    if mapping == "mixed"
                    else (
                        "rep"
                        if index == (0 if mapping == "left" else 1)
                        else "customer"
                    )
                )
                out = io.BytesIO()
                with wave.open(out, "wb") as audio:
                    audio.setparams((1, 2, 16000, 0, "NONE", ""))
                    audio.writeframes(track.tobytes())
                response = client.post(
                    "https://api.groq.com/openai/v1/audio/transcriptions",
                    headers={"Authorization": "Bearer " + key},
                    files={"file": ("channel.wav", out.getvalue(), "audio/wav")},
                    data={
                        "model": "whisper-large-v3-turbo",
                        "language": "en",
                        "response_format": "verbose_json",
                    },
                )
                if not response.is_success:
                    raise Recoverable(
                        f"Groq transcription returned {response.status_code}. Check key and quota, then retry."
                    )
                for segment in response.json()["segments"]:
                    start = max(0, segment["start"])
                    end = min(len(track) / 16000, segment["end"])
                    text = segment["text"].strip()
                    if (
                        text
                        and start < end
                        and any(track[int(start * 16000) : int(end * 16000)])
                    ):
                        turns.append(
                            dict(
                                id=uuid4().hex,
                                role=role,
                                start=start + offset,
                                end=end + offset,
                                text=text,
                            )
                        )
    if not turns:
        raise Recoverable("No speech detected. Check the recording.")
    return sorted(turns, key=lambda t: t["start"])
