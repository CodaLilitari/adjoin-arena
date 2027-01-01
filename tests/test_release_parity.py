"""Offline coverage of the release check. No requests or installation."""
import copy
import hashlib
import json
import unittest

from scripts import check_release_parity as check


def sha(data):
    return hashlib.sha256(data).hexdigest()


class PublicParity(unittest.TestCase):
    def setUp(self):
        self.commit = "4" * 40
        self.assets, self.links, self.data = [], [], {}
        self.release = {"tag_name": "v0.8.2", "released_at": "2020-01-01T00:00:00Z",
                        "commit": {"id": self.commit}, "assets": {"links": self.links}}
        self.calls = []
        for suffix in ("", "-linux-x86_64", "-macos-docker", "-windows-docker"):
            name = "JK_Cross_Server_0.8.2" + suffix + ".zip"
            data = name.encode()
            sidecar = (sha(data) + "  " + name + "\n").encode()
            for filename, body in ((name, data), (name + ".sha256", sidecar)):
                url = check.updater.PROJECT_URL + "/-/releases/v0.8.2/downloads/" + filename
                self.links.append({"name": filename, "url": url})
                self.assets.append({"name": filename, "digest": "sha256:" + sha(body)})
                self.data[url] = body

    def github(self, path):
        if path == "releases/tags/v0.8.2":
            return {"tag_name": "v0.8.2", "assets": self.assets}
        self.assertEqual(path, "commits/v0.8.2")
        return {"sha": self.commit}

    def gitlab(self, url, limit):
        if url.startswith(check.updater.API_URL + "?"):
            return json.dumps([self.release]).encode()
        self.calls.append(url)
        return self.data[url]

    def run_check(self, download=False):
        return check.check("0.8.2", download=download, github=self.github, gitlab=self.gitlab)

    def test_selection_and_anonymous_downloads(self):
        result = self.run_check()
        self.assertEqual(result["commit"], self.commit)
        self.assertEqual(len(result["sha256"]), 4)
        self.assertEqual(len(self.calls), 4)
        self.assertTrue(all(url.endswith(".sha256") for url in self.calls))
        self.calls.clear()
        self.assertTrue(self.run_check(download=True)["archives_downloaded"])
        self.assertCountEqual(self.calls, self.data.keys())

    def test_stale_or_incomplete_mirror(self):
        self.release = json.loads(json.dumps(self.release).replace("0.8.2", "0.8.0"))
        with self.assertRaisesRegex(ValueError, "selected v0.8.0"):
            self.run_check()
        self.release["assets"]["links"].pop(0)
        with self.assertRaisesRegex(ValueError, "no installable release"):
            self.run_check()

    def test_commit_mismatch(self):
        self.release["commit"]["id"] = "7" * 40
        with self.assertRaisesRegex(ValueError, "commits differ"):
            self.run_check()

    def test_duplicate_platform_link(self):
        self.links.append(copy.copy(self.links[-1]))
        with self.assertRaisesRegex(ValueError, "found 2"):
            self.run_check()

    def test_wrong_checksum_content_even_when_both_sites_agree(self):
        wrong = (sha(b"wrong") + "  " + self.links[0]["name"] + "\n").encode()
        self.data[self.links[1]["url"]] = wrong
        self.assets[1]["digest"] = "sha256:" + sha(wrong)
        with self.assertRaisesRegex(ValueError, "SHA256SUMS"):
            self.run_check()

    def test_changed_archive_bytes(self):
        self.data[self.links[-2]["url"]] = b"unexpected"
        self.run_check()
        with self.assertRaisesRegex(ValueError, "differs"):
            self.run_check(download=True)

    def test_direct_url_obeys_panel_rules(self):
        self.links[-1]["direct_asset_url"] = "https://example.com/wrong.zip.sha256"
        with self.assertRaises(ValueError):
            self.run_check()
        self.assertNotIn(self.links[-1]["direct_asset_url"], self.calls)

    def test_missing_github_asset(self):
        self.assets.pop()
        with self.assertRaisesRegex(ValueError, "found 0"):
            self.run_check()
