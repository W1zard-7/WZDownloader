"""The updater checks one release and only offers the official Windows ZIP."""
import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request

from engine import release_update as release

VERSION = "3.0.1"
TAG = f"v{VERSION}"
NAME = f"WZDownloader_{TAG}_Windows_x64.zip"
PREFIX = f"{release.BASE}/download/{TAG}/"


def asset(name, **extra):
    return {"name": name, "browser_download_url": PREFIX + name, **extra}


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.open = self.enterContext(patch.object(release.urllib.request, "build_opener")).return_value.open

    def check(self, current="3.0.0", **values):
        body = json.dumps({"tag_name": TAG, **values}).encode()
        self.open.return_value = io.BytesIO(body)
        return release.latest_release(current, "")

    def test_only_full_package_even_if_component_manifest_is_present(self):
        assets = [asset(f"WZDownloader_Pro_{TAG}.zip"), asset("wzdownloader.user.js"),
                  asset(f"WZ-{TAG}-components.json", size=2048, digest="sha256:" + "a" * 64),
                  asset("WZDownloader_x64.zip"), asset(NAME)]
        result = self.check(assets=assets)
        self.assertTrue(result["updated"])
        self.assertNotIn("incremental", result)
        self.assertEqual(result["path"], PREFIX + NAME)
        self.open.assert_called_once()
        self.assertEqual(self.open.call_args.args[0].full_url, release.API)

    def test_missing_or_untrusted_package_links_to_release_page(self):
        for item in [None, asset(f"WZDownloader_Pro_{TAG}.zip"), asset(NAME, state="starter"),
                     asset(NAME, browser_download_url=PREFIX + NAME + "?next=other"),
                     asset(NAME, browser_download_url="https://example.org/" + NAME),
                     asset("other.zip", browser_download_url=PREFIX + NAME)]:
            with self.subTest(item=item):
                result = self.check(assets=[item])
                self.assertEqual(result["path"], "")
                self.assertEqual(result["msg"], f"{release.BASE}/tag/{TAG}")

    def test_no_same_version_or_downgrade(self):
        for installed in (VERSION, "3.0.2", "3.1.0"):
            self.assertFalse(self.check(installed, assets=[asset(NAME)])["updated"])

    def test_unpublished_or_malformed_releases(self):
        for values in ({"draft": True}, {"prerelease": True}, {"tag_name": "v3.0.1-rc1"},
                       {"tag_name": "v3.0.1/other"}, {"tag_name": None}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                self.check(**values)

    def test_limits_response_and_note_size(self):
        self.assertEqual(len(self.check(body="a" * 6500)["text"]), 6000)
        with self.assertRaisesRegex(ValueError, "发布信息过大"):
            self.check(body="b" * release.MAX_RESPONSE)

    def test_rate_limit_is_explained_without_retrying(self):
        for code in (403, 429):
            self.open.side_effect = HTTPError(release.API, code, "", {"X-RateLimit-Remaining": "0"}, None)
            with self.assertRaisesRegex(ValueError, "检查次数"):
                release.latest_release(VERSION, "")
        self.assertEqual(self.open.call_count, 2)

    def test_reject_redirect_outside_api(self):
        for target in ("http://api.github.com", "https://api.github.com.other.example/"):
            with self.assertRaises(ValueError):
                release.ReleaseRedirects().redirect_request(Request(release.API), None, 302, "", {}, target)
