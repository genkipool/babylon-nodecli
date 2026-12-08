import hashlib
import json
import re

import sys
from os import getenv

import requests
from config.EnvVars import (
    RADIXDLT_APP_VERSION_OVERRIDE,
    RADIXDLT_NGINX_VERSION_OVERRIDE,
    RADIXDLT_CLI_VERSION_OVERRIDE,
    RADIXDLT_GATEWAY_VERSION_OVERRIDE,
)
from utils.utils import Helpers

REPOS_ENV_VARS = {
    "radixdlt/babylon-node": RADIXDLT_APP_VERSION_OVERRIDE,
    "radixdlt/radixdlt-nginx": RADIXDLT_NGINX_VERSION_OVERRIDE,
    "radixdlt/babylon-nginx": RADIXDLT_NGINX_VERSION_OVERRIDE,
    "radixdlt/node-runner": RADIXDLT_CLI_VERSION_OVERRIDE,
    "radixdlt/babylon-nodecli": RADIXDLT_CLI_VERSION_OVERRIDE,
    "radixdlt/babylon-gateway": RADIXDLT_GATEWAY_VERSION_OVERRIDE,
    "radixdlt/radixdlt-network-gateway": RADIXDLT_GATEWAY_VERSION_OVERRIDE,
}


def get_version_override(repo_name: str) -> str:
    return REPOS_ENV_VARS.get(repo_name, None)


def latest_release(repo_name="radixdlt/babylon-node") -> str:
    version_override_env_var = get_version_override(repo_name)
    if version_override_env_var:
        version_override = getenv(version_override_env_var, None)
        if version_override is not None:
            return version_override

    req = requests.Request("GET", f"https://ghproxy.radixdlt.com/{repo_name}")

    prepared = req.prepare()
    prepared.headers["Content-Type"] = "application/json"
    prepared.headers["user-agent"] = "babylonnode-cli"
    resp = Helpers.send_request(prepared, print_response=False, remote=True)
    if not resp.ok:
        print("Failed to get latest release from github. The response was:")
        print(f"https://ghproxy.radixdlt.com/{repo_name}")
        print(f"HTTP Code: {resp.status_code}")
        print("Exitting the command...")
        sys.exit(1)
    json_response = json.loads(resp.content)
    return json_response["tag_name"]


RELEASE_ASSET_URL = re.compile(
    r"^https://github\.com/([^/]+/[^/]+)/releases/download/([^/]+)/([^/?#]+)$"
)


def release_asset_sha256(url: str):
    """Return the sha256 GitHub publishes for a release asset URL.

    None when the URL is not a GitHub release asset or GitHub lists no digest
    for it (releases older than mid 2025 have none). Exits when the release
    cannot be read, so an install never continues on an unchecked download
    by accident.
    """
    match = RELEASE_ASSET_URL.match(url)
    if match is None:
        return None
    repo, tag, name = match.groups()
    resp = requests.get(
        f"https://api.github.com/repos/{repo}/releases/tags/{tag}",
        headers={
            "Accept": "application/vnd.github+json",
            "user-agent": "babylonnode-cli",
        },
        timeout=30,
    )
    if not resp.ok:
        print(
            f"Could not read release {tag} of {repo} from GitHub to check the download."
        )
        print(f"HTTP Code: {resp.status_code}")
        sys.exit(1)
    for asset in resp.json().get("assets", []):
        if asset.get("name") == name:
            digest = asset.get("digest") or ""
            if digest.startswith("sha256:"):
                return digest[len("sha256:") :]
            return None
    print(f"Release {tag} of {repo} has no file named {name}.")
    sys.exit(1)


def file_sha256(path: str) -> str:
    sha = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            sha.update(chunk)
    return sha.hexdigest()


def verify_download(url: str, path: str):
    """Check a downloaded file against the sha256 GitHub publishes for it."""
    expected = release_asset_sha256(url)
    if expected is None:
        print(f"No published sha256 for {url}; only the TLS download was checked.")
        return
    actual = file_sha256(path)
    if actual != expected:
        print(f"The sha256 of {path} is {actual}, but GitHub publishes {expected}.")
        print("The download is not the published file. Exiting...")
        sys.exit(1)
    print(f"Checked {path}: sha256 {actual} matches the published one.")
