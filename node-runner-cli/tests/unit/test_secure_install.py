import hashlib
import os
import stat
import tempfile
import unittest
import unittest.mock

import responses

from config.BaseConfig import BaseConfig
from config.Renderer import Renderer
from github import github

ASSET_URL = (
    "https://github.com/radixdlt/babylon-node/releases/download/v1.4.0.0/lib.zip"
)
RELEASE_API = (
    "https://api.github.com/repos/radixdlt/babylon-node/releases/tags/v1.4.0.0"
)


def mode_of(path):
    return stat.S_IMODE(os.stat(path).st_mode)


class SampleConfig(BaseConfig):
    def __init__(self):
        self.keystore_password = "not-a-real-password"


class SecureInstallTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.file = os.path.join(self.dir.name, "lib.zip")
        with open(self.file, "wb") as f:
            f.write(b"payload")
        self.sha = hashlib.sha256(b"payload").hexdigest()

    def tearDown(self):
        self.dir.cleanup()

    def release(self, digest, name="lib.zip", status=200):
        responses.add(
            responses.GET,
            RELEASE_API,
            json={"assets": [{"name": name, "digest": digest}]},
            status=status,
        )

    def test_url_outside_github_releases_has_no_digest(self):
        self.assertIsNone(github.release_asset_sha256("https://example.org/lib.zip"))

    @responses.activate
    def test_published_digest_is_read(self):
        self.release(f"sha256:{self.sha}")
        self.assertEqual(github.release_asset_sha256(ASSET_URL), self.sha)

    @responses.activate
    def test_asset_without_digest_gives_none(self):
        self.release(None)
        self.assertIsNone(github.release_asset_sha256(ASSET_URL))

    @responses.activate
    def test_missing_asset_exits(self):
        self.release(f"sha256:{self.sha}", name="other.zip")
        with self.assertRaises(SystemExit):
            github.release_asset_sha256(ASSET_URL)

    @responses.activate
    def test_unreadable_release_exits(self):
        self.release(None, status=404)
        with self.assertRaises(SystemExit):
            github.release_asset_sha256(ASSET_URL)

    @responses.activate
    def test_matching_download_passes(self):
        self.release(f"sha256:{self.sha}")
        github.verify_download(ASSET_URL, self.file)

    @responses.activate
    def test_tampered_download_exits(self):
        self.release("sha256:" + "0" * 64)
        with self.assertRaises(SystemExit):
            github.verify_download(ASSET_URL, self.file)

    @responses.activate
    def test_download_without_digest_passes_with_notice(self):
        self.release(None)
        github.verify_download(ASSET_URL, self.file)

    def test_rendered_secret_file_is_owner_only_even_if_it_existed(self):
        path = os.path.join(self.dir.name, "environment")
        with open(path, "w") as f:
            f.write("old")
        os.chmod(path, 0o644)
        renderer = Renderer()
        renderer.rendered = "RADIX_NODE_KEYSTORE_PASSWORD=x\n"
        renderer.to_file(path, mode=0o600)
        self.assertEqual(mode_of(path), 0o600)
        with open(path) as f:
            self.assertEqual(f.read(), "RADIX_NODE_KEYSTORE_PASSWORD=x\n")

    def test_rendered_file_without_mode_keeps_default(self):
        path = os.path.join(self.dir.name, "default.config")
        renderer = Renderer()
        renderer.rendered = "network.id=2\n"
        renderer.to_file(path)
        self.assertEqual(mode_of(path), 0o666 & ~current_umask())

    def test_config_yaml_is_owner_only_even_if_it_existed(self):
        path = os.path.join(self.dir.name, "config.yaml")
        with open(path, "w") as f:
            f.write("old")
        os.chmod(path, 0o644)
        SampleConfig().to_file(path)
        self.assertEqual(mode_of(path), 0o600)
        with open(path) as f:
            self.assertIn("keystore_password", f.read())


def current_umask():
    umask = os.umask(0)
    os.umask(umask)
    return umask


if __name__ == "__main__":
    unittest.main()


class RemoteRequestTests(unittest.TestCase):
    def sent_verify(self, **kwargs):
        import requests
        from unittest import mock

        from utils.utils import Helpers

        prepared = requests.Request("GET", "https://example.org/x").prepare()
        reply = mock.Mock(content=b"{}")
        reply.json.return_value = {}
        with mock.patch.object(requests.Session, "send", return_value=reply) as send:
            Helpers.send_request(prepared, print_response=False, **kwargs)
        return send.call_args.kwargs["verify"]

    def test_internet_fetches_always_verify_tls(self):
        with unittest.mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("VERIFY_SSL", None)
            self.assertIs(self.sent_verify(remote=True), True)

    def test_the_nodes_own_nginx_keeps_the_old_behaviour(self):
        os.environ.pop("VERIFY_SSL", None)
        self.assertIs(self.sent_verify(), False)
