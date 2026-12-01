"""Regression tests for frozen-build paths and non-blocking screen endpoints."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from core import paths as paths_module
from api import config_api


class FrozenPathTests(unittest.TestCase):
    def test_source_paths_point_at_repo_root(self):
        root = paths_module.app_root()
        self.assertTrue((root / "web" / "index.html").exists())
        self.assertEqual(paths_module.config_path(".env"), root / ".env")

    def test_frozen_resources_come_from_the_bundle(self):
        bundle = Path(tempfile.gettempdir()) / "nyx-bundle"
        with mock.patch.object(paths_module, "is_frozen", return_value=True), \
                mock.patch.object(paths_module.sys, "_MEIPASS", str(bundle), create=True):
            self.assertEqual(
                paths_module.resource_path("web", "index.html"),
                bundle / "web" / "index.html",
            )

    def test_frozen_config_lands_next_to_the_executable(self):
        exe = Path(tempfile.gettempdir()) / "Nyx" / "Nyx.exe"
        with mock.patch.object(paths_module, "is_frozen", return_value=True), \
                mock.patch.object(paths_module.sys, "executable", str(exe)):
            self.assertEqual(
                paths_module.config_path("ai_providers.json"),
                exe.parent / "ai_providers.json",
            )


class ProviderConfigPathTests(unittest.TestCase):
    def test_missing_config_is_seeded_from_bundled_template(self):
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td) / "bundle"
            user = Path(td) / "user"
            bundle.mkdir()
            user.mkdir()
            (bundle / "ai_providers.example.json").write_text("[]", encoding="utf-8")

            with mock.patch.object(config_api, "resource_path",
                                   lambda *parts: bundle.joinpath(*parts)), \
                    mock.patch.object(config_api, "_providers_file",
                                      lambda: user / "ai_providers.json"):
                self.assertTrue(config_api._ensure_providers_file())

            self.assertTrue((user / "ai_providers.json").exists())


class BlockingWorkTests(unittest.IsolatedAsyncioTestCase):
    """GDI/clipboard calls must never run on the asyncio event loop."""

    async def _assert_offloaded(self, endpoint, expected_func, expected_result):
        seen = []

        async def fake_to_thread(func, *args, **kwargs):
            seen.append(func)
            return expected_result

        with mock.patch.object(config_api.asyncio, "to_thread", fake_to_thread):
            result = await endpoint()

        self.assertEqual(seen, [expected_func])
        return result

    async def test_screen_signature_is_offloaded(self):
        result = await self._assert_offloaded(
            config_api.screen_signature,
            config_api._grab_screen_signature,
            [1, 2, 3],
        )
        self.assertEqual(result, {"success": True, "grid": [1, 2, 3]})

    async def test_capture_screen_is_offloaded(self):
        result = await self._assert_offloaded(
            config_api.capture_screen,
            config_api._grab_screen_data_url,
            "data:image/jpeg;base64,AAAA",
        )
        self.assertEqual(result["dataUrl"], "data:image/jpeg;base64,AAAA")

    async def test_clipboard_read_is_offloaded(self):
        result = await self._assert_offloaded(
            config_api.read_clipboard,
            config_api._read_clipboard_text,
            "hello",
        )
        self.assertEqual(result, {"success": True, "text": "hello"})

    async def test_audio_device_list_is_offloaded(self):
        result = await self._assert_offloaded(
            config_api.native_audio_devices,
            config_api._list_audio_devices,
            {"devices": [], "defaultIndex": None},
        )
        self.assertEqual(result["devices"], [])


if __name__ == "__main__":
    unittest.main()
