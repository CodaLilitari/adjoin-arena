#!/usr/bin/env python3
"""Check GitHub release digests against the update the control panel sees on GitLab."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from manager import updater

GITHUB = "https://api.github.com/repos/CodaLilitari/adjoin-arena/"
SUFFIXES = ("", "-linux-x86_64", "-macos-docker", "-windows-docker")


def github_json(path):
    request = Request(GITHUB + path, headers={"User-Agent": "Adjoin-Arena-Release-Check/1"})
    with urlopen(request, timeout=20) as response:
        data = response.read(updater.MAX_METADATA + 1)
    if len(data) > updater.MAX_METADATA:
        raise ValueError("GitHub metadata exceeds the configured limit.")
    return updater._json(data)


def unique(items, key, value):
    matches = [item for item in items if isinstance(item, dict) and item.get(key) == value]
    if len(matches) != 1:
        raise ValueError(f"Expected one {value} entry, found {len(matches)}.")
    return matches[0]


def check(version, *, download=False, github=github_json, gitlab=updater.fetch_public):
    version = updater.Version(version).text
    tag = "v" + version
    releases = []

    def observe(url, limit):
        data = gitlab(url, limit)
        if not url.startswith(updater.API_URL + "?"):
            return data
        page = updater._json(data)
        if isinstance(page, list):
            releases.extend(page)
        return data

    # Keep the panel's selection, link precedence, pagination and URL rules.
    panel = updater.ReleaseUpdater(ROOT, ROOT / "state", fetcher=observe)
    selected = panel._check()
    if not selected or selected["tag"] != tag:
        actual = selected["tag"] if selected else "no installable release"
        raise ValueError(f"The updater selected {actual}. Expected {tag}.")
    mirror = unique(releases, "tag_name", tag)
    ref = quote(tag, safe="")
    source = github("releases/tags/" + ref)
    if source["tag_name"] != tag or source.get("draft"):
        raise ValueError(f"Missing published GitHub release {tag}.")
    commit = github("commits/" + ref)["sha"]
    if not re.fullmatch("[0-9a-f]{40}", commit) or commit != mirror["commit"]["id"]:
        raise ValueError("The GitHub and GitLab release commits differ.")
    checked = {}
    for suffix in SUFFIXES:
        archive = f"JK_Cross_Server_{version}{suffix}.zip"
        checksum = archive + ".sha256"
        for name in (archive, checksum):
            asset = unique(source["assets"], "name", name)
            digest = asset["digest"]
            if not re.fullmatch("sha256:[0-9a-f]{64}", digest):
                raise ValueError(f"Missing GitHub SHA-256 for {name}.")
            expected = digest.split(":")[1]
            link = unique(mirror["assets"]["links"], "name", name)
            url = link.get("direct_asset_url") or link["url"]
            updater._trusted_url(url)
            if name == archive:
                checked[name] = expected
                if not download:
                    continue
            data = panel._request(url, updater.MAX_ARCHIVE if name == archive else 4096)
            if hashlib.sha256(data).hexdigest() != expected:
                raise ValueError(f"GitLab download differs from GitHub for {name}.")
            if name == checksum:
                updater._checksums(data, {archive: checked[archive]})
    return {"tag": tag, "commit": commit, "updater": selected["release_url"],
            "archives_downloaded": download, "sha256": checked}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default=(ROOT / "VERSION").read_text().strip(),
                        help="expected updater version (defaults to VERSION)")
    parser.add_argument("--download", action="store_true", help="also fetch all four public GitLab ZIPs")
    options = parser.parse_args()
    try:
        print(json.dumps(check(options.version, download=options.download), indent=2))
    except (KeyError, TypeError, ValueError, OSError, AttributeError) as exc:
        parser.exit(1, f"Release check failed. {exc}\n")
