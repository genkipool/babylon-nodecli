"""The memory profile, the APIs on loopback and nginx's stream module (systemd install)."""

import unittest
import unittest.mock
from io import StringIO
from unittest.mock import patch

from config.CoreSystemDConfig import LOW_MEMORY_JAVA_OPTS, CoreSystemdConfig
from config.Renderer import Renderer
from config.SystemDConfig import SystemDConfig
from setup.SystemDSetup import SystemDSetup


def render(template, settings):
    return (
        Renderer()
        .load_file_based_template(template)
        .render(settings.to_dict())
        .rendered
    )


def settings():
    s = SystemDConfig({})
    s.common_config.genesis_bin_data_file = None
    s.core_node.keydetails.keyfile_path = "/home/radixdlt/babylon-node-config"
    s.core_node.keydetails.keyfile_name = "node-keystore.ks"
    s.core_node.keydetails.keystore_password = "not-a-real-password"
    s.core_node.trusted_node = "someNode"
    s.common_config.host_ip = "192.0.2.1"
    s.common_config.network_id = 2
    s.migration.use_olympia = False
    return s


class ProfilesAndBindsTests(unittest.TestCase):
    def test_low_profile_sets_the_r2_heap_and_malloc_arenas(self):
        s = settings()
        s.core_node.set_memory_profile("low")
        env = render("systemd-environment.j2", s)
        self.assertIn("MALLOC_ARENA_MAX=2\n", env)
        self.assertIn("-Xms2g -Xmx2g", env)
        self.assertIn("-XX:MaxDirectMemorySize=512m", env)
        self.assertEqual(s.core_node.java_opts, LOW_MEMORY_JAVA_OPTS)

    def test_default_profile_keeps_the_12g_heap_and_no_malloc_line(self):
        s = settings()
        s.core_node.set_memory_profile("default")
        env = render("systemd-environment.j2", s)
        self.assertNotIn("MALLOC_ARENA_MAX", env)
        self.assertIn("-Xms12g -Xmx12g", env)

    def test_a_config_yaml_from_before_still_renders(self):
        # A config.yaml written by an older version has none of the new keys.
        core = CoreSystemdConfig({"java_opts": "-Xmx8g"})
        self.assertEqual(core.malloc_arena_max, "")
        self.assertEqual(core.system_api_address, "127.0.0.1")
        self.assertEqual(core.java_opts, "-Xmx8g")

    def test_apis_listen_on_loopback_unless_chosen(self):
        s = settings()
        s.core_node.engine_state_enabled = True
        text = render("systemd-default.config.j2", s)
        self.assertIn("api.bind.address=127.0.0.1\n", text)
        self.assertIn("api.system.bind_address=127.0.0.1\n", text)
        self.assertIn("api.engine_state.bind_address=127.0.0.1\n", text)
        self.assertNotIn("0.0.0.0", text)
        s.core_node.system_api_address = "192.0.2.7"
        text = render("systemd-default.config.j2", s)
        self.assertIn("api.system.bind_address=192.0.2.7\n", text)

    @patch("sys.stdout", new_callable=StringIO)
    def test_nginx_gets_its_stream_module_when_missing(self, _out):
        ran = []

        def shell(cmd, shell=True, fail_on_error=True):
            ran.append(cmd)
            missing = "dpkg -s libnginx-mod-stream" in cmd
            return unittest.mock.Mock(returncode=1 if missing else 0)

        with patch("setup.SystemDSetup.run_shell_command", side_effect=shell):
            SystemDSetup.install_nginx()
        self.assertIn("sudo apt install -y libnginx-mod-stream", ran)

        ran.clear()

        def present(cmd, shell=True, fail_on_error=True):
            ran.append(cmd)
            return unittest.mock.Mock(returncode=0)

        with patch("setup.SystemDSetup.run_shell_command", side_effect=present):
            SystemDSetup.install_nginx()
        self.assertFalse(any("apt install" in c for c in ran))
