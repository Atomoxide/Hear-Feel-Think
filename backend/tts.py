"""Stream one complete text segment from Siyin as 24 kHz mono s16le PCM."""

import logging
import os
from collections.abc import AsyncIterator
from urllib.parse import quote

import httpx


logger = logging.getLogger(__name__)


class TtsError(RuntimeError):
    """The gateway could not deliver the requested PCM stream."""


class TtsAuthError(TtsError):
    """The backend credential is missing or was rejected."""


async def stream_pcm(text: str) -> AsyncIterator[bytes]:
    """Yield complete 16-bit samples as they arrive from a single synthesis."""
    if not text.strip():
        raise ValueError("Siyin requires a non-empty text segment")
    key = os.environ.get("SIYIN_API_KEY", "").strip()
    if not key:
        raise TtsAuthError("SIYIN_API_KEY is missing")
    base = os.environ.get("SIYIN_BASE_URL", "http://127.0.0.1:9881").rstrip("/")
    voice = quote(os.environ.get("SIYIN_VOICE", "si"), safe="")
    url = f"{base}/v1/text-to-speech/{voice}/stream"
    payload = {"text": text, "speed": 0.88, "output_format": "pcm", "sample_rate": 24000}
    headers = {"Authorization": f"Bearer {key}", "Accept": "audio/pcm"}

    try:
        async with httpx.AsyncClient(trust_env=False, timeout=httpx.Timeout(120, connect=5)) as client:
            async with client.stream("POST", url, json=payload, headers=headers) as response:
                if response.status_code in (401, 403):
                    raise TtsAuthError(f"Siyin rejected the credential (HTTP {response.status_code})")
                if response.status_code != 200:
                    raise TtsError(f"Siyin synthesis returned HTTP {response.status_code}")
                meta = response.headers
                logger.debug("Siyin response headers: %s", {
                    name: meta[name] for name in (
                        "content-type", "transfer-encoding", "x-sample-rate", "x-channels",
                        "x-format", "x-voice", "x-postprocess",
                    ) if name in meta
                })
                if meta.get("content-type", "").partition(";")[0].strip().lower() != "audio/pcm":
                    raise TtsError("Siyin returned an unexpected content type")
                for name, value in (("x-sample-rate", "24000"), ("x-channels", "1"), ("x-format", "pcm_s16le")):
                    if meta.get(name, value) != value:
                        raise TtsError(f"Unexpected Siyin {name}")

                tail = b""
                received = False
                async for chunk in response.aiter_bytes():
                    data = tail + chunk
                    end = len(data) - len(data) % 2
                    tail = data[end:]
                    if end:
                        received = True
                        yield data[:end]
                if tail:
                    raise TtsError("Siyin PCM ended mid-sample")
                if not received:
                    raise TtsError("Siyin returned an empty PCM stream")
    except httpx.RequestError as exc:
        raise TtsError(f"Siyin transport failed ({type(exc).__name__})") from exc
