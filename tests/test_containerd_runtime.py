import shlex
import unittest
from unittest.mock import Mock

from docker_manager import DockerManager
from runtime_selector import container_cli


class ContainerRuntimeTests(unittest.TestCase):
    def test_socket_and_namespace_are_single_arguments(self):
        cli = container_cli("nerdctl", "/run/path with spaces/sock", "bench;test")
        self.assertEqual(shlex.split(cli), [
            "nerdctl", "--address", "/run/path with spaces/sock", "--namespace", "bench;test"])
        self.assertEqual(container_cli("docker", "/other", "test"), "docker")
        self.assertEqual(container_cli("nerdctl"), "nerdctl")

    def test_chunked_load_uses_selected_namespace_only_once(self):
        ssh = Mock(container_cli="nerdctl --namespace aisbench")
        ssh.execute.return_value = (0, "", "")

        def stream(command, callback, timeout):
            callback("Loaded ima")
            callback("ge: registry.example/test:v1\n")
            return 0

        ssh.execute_with_callback.side_effect = stream
        manager = DockerManager(ssh)
        self.assertEqual(manager.load_image("/tmp/my image.tar"), (True, "registry.example/test:v1"))
        self.assertEqual(ssh.execute_with_callback.call_count, 1)
        self.assertEqual(ssh.execute_with_callback.call_args.args[0],
                         "nerdctl --namespace aisbench load -i '/tmp/my image.tar'")
        ssh.execute.assert_called_once_with(
            "nerdctl --namespace aisbench image inspect registry.example/test:v1 >/dev/null")
