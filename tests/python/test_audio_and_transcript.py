"""Audio mixer and diarized transcript regression tests (no devices/network)."""

import asyncio
import sys
import threading
import unittest

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import numpy as np

from api.session_manager import InterviewSession
from services.audio_capture import NativeAudioCapture
from services.audio_capture import MAX_BUFFER_SAMPLES
from services.audio_capture import _interleave_stereo
from services.stt_service import DeepgramManager


class AudioMixerTests(unittest.TestCase):
    def _capture(self):
        cap = NativeAudioCapture.__new__(NativeAudioCapture)
        cap._lock = threading.Lock()
        return cap

    def test_pop_consumes_partial_chunks(self):
        cap = self._capture()
        buf = [np.arange(1024, dtype=np.float32)]

        first = cap._pop(buf, 480)
        self.assertEqual(first.size, 480)
        self.assertEqual(buf[0].size, 544)

        second = cap._pop(buf, 480)
        self.assertEqual(second.size, 480)
        self.assertEqual(buf[0].size, 64)
        self.assertTrue(np.array_equal(first[:64], second[:64]) is False)

    def test_pop_returns_available_samples_when_buffer_is_small(self):
        cap = self._capture()
        buf = [np.ones(100, dtype=np.float32)]

        out = cap._pop(buf, 480)
        self.assertEqual(out.size, 100)
        self.assertEqual(buf, [])

    def test_pop_drops_audio_that_is_too_far_behind(self):
        cap = self._capture()
        buf = [np.ones(20000, dtype=np.float32) for _ in range(5)]

        out = cap._pop(buf, 480)

        self.assertEqual(out.size, 480)
        total = sum(chunk.size for chunk in buf)
        self.assertLessEqual(total, MAX_BUFFER_SAMPLES)

    def test_single_oversized_chunk_is_trimmed(self):
        cap = self._capture()
        buf = [np.arange(MAX_BUFFER_SAMPLES * 2, dtype=np.float32)]

        cap._pop(buf, 480)

        self.assertEqual(sum(chunk.size for chunk in buf), MAX_BUFFER_SAMPLES)
        # The newest samples are kept, not the stale ones.
        self.assertEqual(int(buf[0][-1]), MAX_BUFFER_SAMPLES * 2 - 1)

    def test_interleave_stereo_keeps_mic_on_even_samples(self):
        mic = np.array([1.0, 2.0, 3.0], dtype=np.float32)
        system = np.array([10.0, 20.0, 30.0], dtype=np.float32)

        frame = _interleave_stereo(mic, system)

        self.assertEqual(frame.size, 6)
        np.testing.assert_array_equal(frame[0::2], mic)
        np.testing.assert_array_equal(frame[1::2], system)

    def test_interleave_rejects_mismatched_lengths(self):
        with self.assertRaises(ValueError):
            _interleave_stereo(
                np.zeros(3, dtype=np.float32),
                np.zeros(4, dtype=np.float32),
            )


class TranscriptRoleTests(unittest.IsolatedAsyncioTestCase):
    async def test_first_voice_is_interviewer_second_is_candidate(self):
        session = InterviewSession("test-transcript")
        messages = []

        async def capture(_type, payload):
            messages.append((_type, payload))

        session._send_json = capture
        session.state["auto_mode_enabled"] = False

        await session.on_transcript({
            "speaker": 7, "transcript": "What is two sum?", "is_final": True,
        })
        await session.on_transcript({
            "speaker": 3, "transcript": "Use a hash map.", "is_final": True,
        })

        roles = [payload.get("role") for _type, payload in messages]
        self.assertEqual(roles, ["interviewer", "candidate"])
        self.assertEqual(session._role_for_speaker(7), "interviewer")
        self.assertEqual(session._role_for_speaker(3), "candidate")

    async def test_only_interviewer_speech_is_buffered(self):
        session = InterviewSession("test-buffer")
        session.state["auto_mode_enabled"] = False

        async def noop(_type, payload):
            return None

        session._send_json = noop
        await session.on_transcript({
            "speaker": 0, "transcript": "Explain REST.", "is_final": True,
        })
        await session.on_transcript({
            "speaker": 1, "transcript": "It is a style.", "is_final": True,
        })

        self.assertEqual(session.transcript_buffer, "Explain REST.")

    async def test_split_channels_pin_roles_regardless_of_speaker_order(self):
        session = InterviewSession("test-channels")
        session.state["native_channels"] = 2
        roles = []

        async def capture(_type, payload):
            roles.append(payload.get("role"))

        session._send_json = capture
        # Mic (channel 0) speaks first, but is always the candidate.
        await session.on_transcript({
            "speaker": 0, "channel": 0, "transcript": "Hello.",
            "is_final": True, "speech_final": True,
        })
        await session.on_transcript({
            "speaker": 0, "channel": 1, "transcript": "Tell me about REST.",
            "is_final": True, "speech_final": True,
        })

        self.assertEqual(roles, ["candidate", "interviewer"])
        self.assertEqual(session._speaker_roles, {})

    async def test_final_segments_accumulate_until_speech_final(self):
        session = InterviewSession("test-utterance")
        session.state["native_channels"] = 2

        async def noop(_type, payload):
            return None

        session._send_json = noop
        await session.on_transcript({
            "channel": 1, "transcript": "First part",
            "is_final": True, "speech_final": False,
        })
        await session.on_transcript({
            "channel": 1, "transcript": "and second part?",
            "is_final": True, "speech_final": True,
        })

        self.assertEqual(session.transcript_buffer, "First part and second part?")
        self.assertIsNotNone(session.silence_timer)
        session.silence_timer.cancel()

    async def test_interim_does_not_schedule_an_answer(self):
        session = InterviewSession("test-interim")
        session.state["native_channels"] = 2
        session.state["auto_mode_enabled"] = True

        async def noop(_type, payload):
            return None

        session._send_json = noop
        await session.on_transcript({
            "channel": 1, "transcript": "partial question",
            "is_final": False, "speech_final": False,
        })

        self.assertIsNone(session.silence_timer)
        self.assertEqual(session.transcript_buffer, "")


class DeepgramReconnectTests(unittest.IsolatedAsyncioTestCase):
    def _manager(self):
        mgr = DeepgramManager.__new__(DeepgramManager)
        mgr.stop_event = asyncio.Event()
        mgr.is_connected = False
        mgr.dg_connection = None
        mgr.deepgram = None
        mgr._reconnect_attempts = 0
        mgr._max_reconnect_attempts = 5
        mgr._reconnect_base_delay = 1.0
        mgr._reconnect_task = None
        mgr._reconnecting = False
        return mgr

    async def test_error_and_close_share_one_reconnect_loop(self):
        mgr = self._manager()

        await mgr.on_error(error="socket died")
        await mgr.on_close()

        task = mgr._reconnect_task
        self.assertIsNotNone(task)
        self.assertFalse(task.done())

        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task

    async def test_no_reconnect_after_deliberate_finish(self):
        mgr = self._manager()
        mgr.stop_event.set()

        await mgr.on_error(error="boom")
        await mgr.on_close()

        self.assertIsNone(mgr._reconnect_task)

    async def test_open_is_what_resets_the_backoff(self):
        mgr = self._manager()
        mgr._reconnect_attempts = 4

        await mgr.on_close()
        self.assertTrue(mgr._reconnect_task is not None)
        mgr._reconnect_task.cancel()
        self.assertEqual(mgr._reconnect_attempts, 4)

        await mgr.on_open()
        self.assertEqual(mgr._reconnect_attempts, 0)


class LiveOptionsTests(unittest.TestCase):
    def test_utterance_end_respects_the_api_minimum(self):
        # Below 1000 ms Deepgram rejects the socket with HTTP 400; the SDK
        # swallows that, which looks exactly like a silent transcription.
        mgr = DeepgramManager(None, channels=2)
        options = mgr._live_options(["kubernetes"])
        self.assertGreaterEqual(options.utterance_end_ms, 1000)

    def test_endpointing_is_low_latency(self):
        mgr = DeepgramManager(None, channels=2)
        options = mgr._live_options(["kubernetes"])
        self.assertLessEqual(options.endpointing, 400)
        self.assertTrue(options.interim_results)


if __name__ == "__main__":
    unittest.main()
