import os
import unittest
from contextlib import aclosing
from unittest.mock import patch

import httpx

from backend.tts import TtsError, stream_pcm


class Chunks(httpx.AsyncByteStream):
    def __init__(self, *chunks):
        self.chunks = chunks
        self.closed = False

    async def __aiter__(self):
        for chunk in self.chunks:
            yield chunk

    async def aclose(self):
        self.closed = True


class PcmStreamTests(unittest.IsolatedAsyncioTestCase):
    def gateway(self, *chunks, headers=None):
        body = Chunks(*chunks)
        response = httpx.Response(200, headers={"Content-Type": "audio/pcm", **(headers or {})}, stream=body)
        client = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: response))
        self.enterContext(patch.dict(os.environ, {"SIYIN_API_KEY": "test-only"}))
        self.enterContext(patch("backend.tts.httpx.AsyncClient", return_value=client))
        return body

    async def test_empty_success_is_synthesis_failure(self):
        self.gateway()
        with self.assertRaisesRegex(TtsError, "empty PCM"):
            await anext(stream_pcm("你好。"))

    async def test_split_samples_preserve_every_byte(self):
        self.gateway(b"a", b"bc", b"def")
        self.assertEqual([chunk async for chunk in stream_pcm("你好。")], [b"ab", b"cdef"])

    async def test_truncated_last_sample_fails_after_valid_audio(self):
        self.gateway(b"abc")
        stream = stream_pcm("你好。")
        self.assertEqual(await anext(stream), b"ab")
        with self.assertRaisesRegex(TtsError, "mid-sample"):
            await anext(stream)

    async def test_early_close_releases_stream(self):
        body = self.gateway(b"ab", b"cd")
        async with aclosing(stream_pcm("你好。")) as stream:
            self.assertEqual(await anext(stream), b"ab")
        self.assertTrue(body.closed)

    async def test_incompatible_sample_rate_fails_before_audio(self):
        self.gateway(b"ab", headers={"X-Sample-Rate": "16000"})
        with self.assertRaisesRegex(TtsError, "x-sample-rate"):
            await anext(stream_pcm("你好。"))
