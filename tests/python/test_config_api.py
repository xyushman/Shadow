"""Tests for the provider verification endpoints.

Run from the repo root:  python -m unittest discover -s tests/python
"""
import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import orjson
from fastapi import HTTPException

from api import config_api


class VerifyProviderTests(unittest.TestCase):
    def _call(self, providers, endpoint, request):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ai_providers.json"
            path.write_bytes(orjson.dumps(providers))
            with mock.patch.object(config_api, "_providers_file", return_value=path):
                return asyncio.run(endpoint(request))

    def test_unknown_provider_keeps_its_404(self):
        with self.assertRaises(HTTPException) as ctx:
            self._call(
                [{"name": "other"}],
                config_api.verify_ai_provider,
                config_api.ProviderVerifyRequest(name="missing", model="m"),
            )
        self.assertEqual(ctx.exception.status_code, 404)

    def test_unknown_vision_provider_keeps_its_404(self):
        with self.assertRaises(HTTPException) as ctx:
            self._call(
                [{"name": "other", "supportsVision": True}],
                config_api.verify_vision_ai_provider,
                config_api.ProviderVerifyRequest(name="missing", model="m"),
            )
        self.assertEqual(ctx.exception.status_code, 404)

    def test_non_vision_provider_keeps_its_400(self):
        with self.assertRaises(HTTPException) as ctx:
            self._call(
                [{"name": "text-only", "supportsVision": False}],
                config_api.verify_vision_ai_provider,
                config_api.ProviderVerifyRequest(name="text-only", model="m"),
            )
        self.assertEqual(ctx.exception.status_code, 400)

    def test_provider_without_a_name_is_skipped_not_a_crash(self):
        with self.assertRaises(HTTPException) as ctx:
            self._call(
                [{"models": ["m"]}],
                config_api.verify_ai_provider,
                config_api.ProviderVerifyRequest(name="missing", model="m"),
            )
        self.assertEqual(ctx.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
