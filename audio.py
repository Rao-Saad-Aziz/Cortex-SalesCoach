"""Audio object storage.

Local mode (default for development / worker):

    AUDIO_BACKEND=local        (or unset)
    AUDIO_STORAGE_DIR=data/audio

Supabase Storage mode (serverless / Vercel):

    AUDIO_BACKEND=supabase
    SUPABASE_URL=https://<project>.supabase.co
    SUPABASE_SERVICE_KEY=<service-role key>
    SUPABASE_BUCKET=salescoach-audio

Blob keys are ``<call-id>.wav`` in both modes. The public sample is always
served from the bundled assets directory.
"""

import io
import os
from pathlib import Path

from store import ROOT, storage

DEMO = ROOT / "assets/demo.wav"


def backend():
    return os.getenv("AUDIO_BACKEND", "local").lower()


def _client():
    from supabase import create_client

    url = os.environ["SUPABASE_URL"]
    key = os.environ["SUPABASE_SERVICE_KEY"]
    return create_client(url, key)


def bucket():
    return os.getenv("SUPABASE_BUCKET", "salescoach-audio")


def save(cid: str, data: bytes) -> None:
    """Persist decoded PCM WAV bytes for a call."""
    if backend() == "supabase":
        client = _client()
        client.storage.from_(bucket()).upload(
            cid + ".wav", io.BytesIO(data),
            file_options={"content-type": "audio/wav", "upsert": True},
        )
    else:
        (storage() / (cid + ".wav")).write_bytes(data)


def read(cid: str) -> bytes:
    if backend() == "supabase":
        return _client().storage.from_(bucket()).download(cid + ".wav")
    return (storage() / (cid + ".wav")).read_bytes()


def local_path(cid: str) -> str:
    """Filesystem path for decoders/transcribers; downloads from Supabase if needed.

    The path is only used by code with a writable local scratch directory
    (e.g. a Vercel Background Function's ``/tmp``) and is removed by caller.
    """
    if backend() == "supabase":
        scratch = Path(os.getenv("AUDIO_SCRATCH", "/tmp"))
        scratch.mkdir(parents=True, exist_ok=True)
        target = scratch / (cid + ".wav")
        target.write_bytes(read(cid))
        return str(target)
    return str(storage() / (cid + ".wav"))


def signed_url(cid: str, expires: int = 3600) -> str:
    """Return a URL suitable for an authenticated <audio> element."""
    if backend() == "supabase":
        result = _client().storage.from_(bucket()).create_signed_url(
            cid + ".wav", expires
        )
        return result.signed_url
    # Local dev: the API serves it with an authorized range request.
    return "/api/calls/" + cid + "/audio"
