"""Linux integration check. Set AISBENCH_SMOKE_IMAGE_TAR to a tagged Python image."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from uuid import uuid4

from docker_manager import DockerManager
from runtime_selector import container_cli


class LocalCommands:
    def __init__(self, cli):
        self.container_cli = cli

    def execute(self, command, timeout=300):
        result = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=timeout)
        return result.returncode, result.stdout, result.stderr

    def execute_with_callback(self, command, callback=None, timeout=300):
        code, out, err = self.execute(command, timeout)
        if callback:
            callback(out + err)
        return code


@unittest.skipUnless(os.environ.get("AISBENCH_SMOKE_IMAGE_TAR"), "requires a Linux runtime and image tar")
class RuntimeSmokeTests(unittest.TestCase):
    def test_container_lifecycle(self):
        backend = os.environ.get("AISBENCH_SMOKE_BACKEND", "nerdctl")
        cli = container_cli(backend, os.environ.get("AISBENCH_SMOKE_SOCKET", ""),
                            os.environ.get("AISBENCH_SMOKE_NAMESPACE", "aisbench-ci"))
        commands = LocalCommands(cli)
        manager = DockerManager(commands)
        ok, message = manager.check_runtime()
        self.assertTrue(ok, message)
        archive = os.environ["AISBENCH_SMOKE_IMAGE_TAR"]
        ok, image = manager.load_image(archive, print, manager.get_image_name_from_tar(archive))
        self.assertTrue(ok, image)
        self.assertTrue(manager.image_exists(image))
        self.assertTrue(manager.list_images())
        name = "aisbench-test-" + uuid4().hex
        with tempfile.TemporaryDirectory() as tmp:
            model = Path(tmp, "model")
            model.mkdir()
            (model / "config.json").write_text("{}")
            code = Path(tmp, "code")
            code.mkdir()
            (code / "test.py").write_text("print('ok')")
            self.addCleanup(manager.remove_container, name)
            ok, message = manager.create_container(image, str(model), name, print)
            self.assertTrue(ok, message)
            self.assertTrue(manager.container_is_running())
            ok, message = manager.copy_code_into_container(str(code), print)
            self.assertTrue(ok, message)
            self.assertEqual(manager.exec_in_container(f"test -f {model}/config.json"), 0)
            self.assertEqual(manager.exec_in_container("python3 test.py"), 0)
            result = Path(tmp, "result.txt")
            self.assertTrue(manager.copy_from_container(manager.code_mount_path + "/test.py", str(result)))
            self.assertEqual(result.read_text(), "print('ok')")
            self.assertIn(name, [row["name"] for row in manager.list_managed_containers()])
            self.assertEqual(commands.execute(f"{cli} logs --tail 1 {name}")[0], 0)
            self.assertEqual(commands.execute(f"{cli} stop {name}")[0], 0)
            self.assertEqual(manager.read_test_state(name), manager.TEST_STATE_INITIALIZED)
            self.assertTrue(manager.remove_container(name))
            self.assertFalse(manager.container_exists(name))
