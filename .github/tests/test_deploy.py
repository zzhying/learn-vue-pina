"""用隔离的 Docker/HTTP 替身执行真实发布脚本，不接触服务器或本机 Docker。"""

import gzip
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE_SHA = "a" * 40

# 同一段替身程序根据可执行文件名模拟不同命令，以临时文件记录镜像、服务和调用历史。
# 通过 MOCK_* 环境变量注入故障；按镜像匹配的开关支持星号表示所有版本。
# 替身仅操作临时文件，不连接真实 Docker 或 HTTP 服务。
MOCK_COMMAND = r"""
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import signal
import sys
import time

root = Path(os.environ["MOCK_ROOT"])
command = Path(sys.argv[0]).name
args = sys.argv[1:]
ref = os.environ.get("IMAGE_REF", "")
active = root / "active"

def matches(name, image):
    return os.environ.get(name) in ("*", image)

if command == "mv":
    if os.environ.get("MOCK_COMMIT_FAIL"):
        sys.exit(1)
    os.replace(args[-2], args[-1])
    if os.environ.get("MOCK_INTERRUPT_COMMIT"):
        os.kill(os.getppid(), signal.SIGTERM)
        time.sleep(0.05)
    sys.exit(0)

if command == "sha256sum":
    print(hashlib.sha256(Path(args[0]).read_bytes()).hexdigest() + "  " + args[0])
    sys.exit(0)

if command == "flock":
    if os.environ.get("MOCK_LOCK_BUSY"):
        sys.exit(1)
    fcntl.flock(int(args[-1]), fcntl.LOCK_EX)
    sys.exit(0)

if command == "curl":
    current = active.read_text() if active.exists() else ""
    if matches("MOCK_HTTP_FAIL", current):
        sys.exit(22)
    print("<html>welcome</html>" if matches("MOCK_MISSING_APP", current) else '<div id="app"></div>')
    sys.exit(0)

with (root / "calls").open("a") as log:
    log.write(json.dumps({"args": args, "ref": ref}) + "\n")
if args[0] == "load":
    loaded = gzip.decompress(Path(args[2]).read_bytes()).decode()
    if matches("MOCK_LOAD_FAIL", loaded):
        sys.exit(1)
    (root / "loaded").write_text(loaded)
    (root / "images").mkdir(exist_ok=True)
    (root / "images" / loaded).touch()
    sys.exit(0)
if args == ["info"]:
    sys.exit(1 if os.environ.get("MOCK_DOCKER_DOWN") else 0)
if args[:2] == ["image", "inspect"]:
    loaded = args[-1]
    if (not (root / "images" / loaded).exists()
            or matches("MOCK_INSPECT_FAIL", loaded)
            or os.environ.get("MOCK_DOCKER_DOWN")):
        sys.exit(1)
    if args[3] == "{{.Id}}":
        print("sha256:" + "f" * 64 if matches("MOCK_LOADED_WRONG_ID", loaded) else loaded)
    else:
        print("linux/arm64" if matches("MOCK_WRONG_PLATFORM", loaded) else "linux/amd64")
    sys.exit(0)
if args[0] == "inspect":
    current = active.read_text() if active.exists() else ""
    if args[2] == "{{.Image}}":
        print("wrong-image" if matches("MOCK_WRONG_IMAGE", current) else current)
    else:
        print("unhealthy" if matches("MOCK_UNHEALTHY", current) else "healthy")
    sys.exit(0)
if args == ["compose", "version"]:
    print("Docker Compose version v2.39.0")
    sys.exit(0)
if args[0] != "compose" or args[1:3] != ["--project-name", "learn-vue"]:
    sys.exit(99)
action = args[7]
if action == "config":
    sys.exit(1 if matches("MOCK_CONFIG_FAIL", ref) else 0)
if action == "pull":
    sys.exit(97)
if action == "up":
    if args[args.index("--pull") + 1] != "never":
        sys.exit(96)
    active.write_text(ref)
    if matches("MOCK_SLOW_UP", ref):
        time.sleep(0.5)
    sys.exit(1 if matches("MOCK_UP_FAIL", ref) else 0)
if action == "ps":
    print("container-id" if active.exists() and active.read_text() else "")
    sys.exit(0)
if action == "stop":
    active.write_text("")
    sys.exit(0)
if action == "logs":
    sys.exit(0)
sys.exit(98)
"""


def image(number):
    return f"sha256:{number:064x}"


class DeployTests(unittest.TestCase):
    def setUp(self):
        # 每个测试独享交付目录、发布状态和替身命令，结束后自动清理，互不污染。
        self.temp = tempfile.TemporaryDirectory(prefix="learn-vue-deploy-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bundle = self.root / "bundle"
        self.bundle.mkdir()
        shutil.copyfile(ROOT / ".github/scripts/deploy.sh", self.bundle / "deploy.sh")
        shutil.copyfile(ROOT / "deploy/compose.yml", self.bundle / "compose.yml")
        binary_dir = self.root / "bin"
        binary_dir.mkdir()
        # 替身目录置于 PATH 最前面，使真实 Bash 脚本调用测试命令而非系统服务。
        for name in ("docker", "curl", "flock", "mv", "sha256sum"):
            path = binary_dir / name
            path.write_text(f"#!{sys.executable}\n" + MOCK_COMMAND)
            path.chmod(0o755)
        self.deploy_root = self.root / "app"
        self.env = {
            **os.environ,
            "PATH": f"{binary_dir}{os.pathsep}{os.environ['PATH']}",
            "MOCK_ROOT": str(self.root),
            "DEPLOY_ROOT": str(self.deploy_root),
            "DEPLOY_HEALTH_ATTEMPTS": "1",
            "DEPLOY_HEALTH_INTERVAL": "0",
            "PYTHONDONTWRITEBYTECODE": "1",
        }

    def command(self, number=1, release=None, ref=None, delivery=None):
        # 简化归档只压缩镜像 ID，由替身加载；哈希仍按实际字节计算，以验证完整性检查。
        archive = gzip.compress(image(number).encode(), mtime=0)
        if delivery != "cached":
            (self.bundle / "image.tar.gz").write_bytes(archive)
        command = [
            "bash",
            str(self.bundle / "deploy.sh"),
            ref or image(number),
            release or f"{number}-1",
            SOURCE_SHA,
            str(number),
            hashlib.sha256(archive).hexdigest(),
        ]
        return command + ([delivery] if delivery is not None else [])

    def deploy(self, number=1, release=None, ref=None, delivery=None, **environment):
        return subprocess.run(
            self.command(number, release, ref, delivery),
            env={**self.env, **environment},
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )

    def probe(self, ref=None, **environment):
        return subprocess.run(
            ["bash", str(self.bundle / "deploy.sh"), "--probe", ref or image(1)],
            env={**self.env, **environment},
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )

    def cache_image(self, number):
        (self.root / "images").mkdir(exist_ok=True)
        (self.root / "images" / image(number)).touch()

    def load_count(self):
        return sum(
            json.loads(line)["args"][0] == "load"
            for line in (self.root / "calls").read_text().splitlines()
        )

    def seed(self):
        # 先发布版本 1 作为已知成功基线，后续故障场景据此判断服务是否正确恢复。
        result = self.deploy()
        self.assertEqual(result.returncode, 0, result.stderr)

    def state(self):
        return (self.deploy_root / "successful-releases").read_text().splitlines()

    def calls(self, action):
        return [
            item
            for line in (self.root / "calls").read_text().splitlines()
            if len((item := json.loads(line))["args"]) > 7 and item["args"][7] == action
        ]

    def assert_old_preserved(self):
        # 同时断言运行中的镜像和成功记录，避免只恢复其中一项造成状态不一致。
        self.assertEqual((self.root / "active").read_text(), image(1))
        self.assertEqual(self.state(), ["1-1"])

    def test_initial_success_records_image_id_source_and_compose(self):
        self.seed()
        directory = self.deploy_root / "releases/1-1"
        self.assertEqual((directory / "image-ref").read_text().strip(), image(1))
        self.assertEqual((directory / "source-sha").read_text().strip(), SOURCE_SHA)
        self.assertEqual(
            (directory / "compose.yml").read_bytes(),
            (self.bundle / "compose.yml").read_bytes(),
        )
        self.assertEqual(self.state(), ["1-1"])

    def test_probe_miss_needs_no_archive_and_does_not_change_service(self):
        result = self.probe()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "archive\n")
        self.assertFalse(self.deploy_root.exists())
        self.assertFalse((self.root / "active").exists())
        self.assertEqual(self.load_count(), 0)

    def test_probe_hit_validates_identity_without_loading(self):
        self.seed()
        result = self.probe()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "cached\n")
        self.assert_old_preserved()
        self.assertEqual(self.load_count(), 1)

    def test_probe_rejects_wrong_id_platform_and_unavailable_daemon(self):
        self.seed()
        for variable in (
            "MOCK_LOADED_WRONG_ID",
            "MOCK_WRONG_PLATFORM",
            "MOCK_DOCKER_DOWN",
        ):
            with self.subTest(variable=variable):
                result = self.probe(**{variable: "*"})
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assert_old_preserved()

    def test_probe_rejects_mutable_or_malicious_references(self):
        for ref in ("learn-vue:latest", image(1) + ";false"):
            with self.subTest(ref=ref):
                result = self.probe(ref)
                self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "calls").exists())

    def test_cached_deployment_needs_no_archive_but_applies_new_config(self):
        self.seed()
        (self.bundle / "image.tar.gz").unlink()
        (self.bundle / "compose.yml").write_text("# 本次配置\nservices: {}\n")
        result = self.deploy(release="1-2", delivery="cached")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.load_count(), 1)
        self.assertEqual(self.state(), ["1-2", "1-1"])
        directory = self.deploy_root / "releases/1-2"
        self.assertEqual((directory / "image-delivery").read_text(), "cached\n")
        self.assertEqual(
            (directory / "compose.yml").read_bytes(),
            (self.bundle / "compose.yml").read_bytes(),
        )
        self.assertEqual(len(self.calls("up")), 2)
        self.assertIn("容器与首页健康检查", result.stdout)
        self.assertIn("跳过归档传输与加载", result.stdout)
        self.assertNotIn("[服务器][开始] 加载镜像", result.stdout)

    def test_cached_identity_revalidated_after_probe_before_changing_service(self):
        self.seed()
        self.cache_image(2)
        self.assertEqual(self.probe(image(2)).stdout, "cached\n")
        (self.root / "images" / image(2)).unlink()
        result = self.deploy(2, delivery="cached")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("镜像不存在或无法读取", result.stderr)
        self.assert_old_preserved()
        self.assertEqual(len(self.calls("up")), 1)
        self.assertEqual(self.load_count(), 1)

    def test_cached_wrong_identity_and_platform_never_start_service(self):
        self.seed()
        self.cache_image(2)
        for attempt, variable in enumerate(
            ("MOCK_LOADED_WRONG_ID", "MOCK_WRONG_PLATFORM", "MOCK_INSPECT_FAIL"), 1
        ):
            with self.subTest(variable=variable):
                result = self.deploy(
                    2, release=f"2-{attempt}", delivery="cached", **{variable: image(2)}
                )
                self.assertNotEqual(result.returncode, 0)
                self.assert_old_preserved()
        self.assertEqual(len(self.calls("up")), 1)
        self.assertEqual(self.load_count(), 1)

    def test_cached_failures_still_roll_back_image_and_original_config(self):
        self.seed()
        self.cache_image(2)
        (self.bundle / "compose.yml").write_text("# 新配置\nservices: {}\n")
        for attempt, variable in enumerate(
            (
                "MOCK_UNHEALTHY",
                "MOCK_HTTP_FAIL",
                "MOCK_MISSING_APP",
                "MOCK_WRONG_IMAGE",
                "MOCK_UP_FAIL",
            ),
            1,
        ):
            with self.subTest(variable=variable):
                result = self.deploy(
                    2, release=f"2-{attempt}", delivery="cached", **{variable: image(2)}
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("回滚成功", result.stderr)
                self.assertIn("[服务器][开始] 失败恢复", result.stdout)
                self.assert_old_preserved()
                self.assertEqual(
                    self.calls("up")[-1]["args"][6],
                    str(self.deploy_root / "releases/1-1/compose.yml"),
                )
        self.assertEqual(self.load_count(), 1)

    def test_invalid_delivery_mode_never_reaches_docker(self):
        result = self.deploy(delivery="anything")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "calls").exists())

    def test_stage_timings_include_success_and_original_failure_status(self):
        result = self.deploy()
        self.assertEqual(result.returncode, 0, result.stderr)
        for phase in (
            "等待发布锁",
            "归档 SHA-256 校验",
            "加载镜像",
            "镜像身份与平台校验",
            "启动服务",
            "容器与首页健康检查",
            "提交成功记录",
        ):
            self.assertRegex(
                result.stdout, rf"\[服务器\]\[结束\] {phase}：\d+s，退出码 0"
            )
        result = self.deploy(2, MOCK_LOAD_FAIL=image(2))
        self.assertNotEqual(result.returncode, 0)
        self.assertRegex(result.stdout, r"加载镜像：\d+s，退出码 1")
        self.assertRegex(result.stdout, r"\[服务器\]\[总耗时\] \d+s，退出码 1")
        self.assert_old_preserved()

    def test_load_failure_does_not_replace_current_service(self):
        self.seed()
        result = self.deploy(2, MOCK_LOAD_FAIL=image(2))
        self.assertNotEqual(result.returncode, 0)
        self.assert_old_preserved()
        self.assertEqual(len(self.calls("up")), 1)

    def test_health_failure_restores_image_id_and_original_compose(self):
        self.seed()
        (self.bundle / "compose.yml").write_text("# 新版本配置\nservices: {}\n")
        result = self.deploy(2, MOCK_UNHEALTHY=image(2))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("回滚成功", result.stderr)
        self.assert_old_preserved()
        self.assertEqual(
            self.calls("up")[-1]["args"][6],
            str(self.deploy_root / "releases/1-1/compose.yml"),
        )

    # 替身先切换活动镜像再返回失败，覆盖 Compose 已部分执行的情况。
    def test_partial_up_failure_rolls_back(self):
        self.seed()
        result = self.deploy(2, MOCK_UP_FAIL=image(2))
        self.assertNotEqual(result.returncode, 0)
        self.assert_old_preserved()

    def test_invalid_compose_does_not_start_update(self):
        self.seed()
        result = self.deploy(2, MOCK_CONFIG_FAIL=image(2))
        self.assertNotEqual(result.returncode, 0)
        self.assert_old_preserved()
        self.assertEqual(len(self.calls("up")), 1)

    def test_first_failure_stops_broken_service(self):
        result = self.deploy(MOCK_UNHEALTHY=image(1))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("首次发布失败", result.stderr)
        self.assertFalse((self.deploy_root / "successful-releases").exists())
        self.assertEqual((self.root / "active").read_text(), "")

    def test_rollback_failure_is_reported_without_changing_success_record(self):
        self.seed()
        result = self.deploy(2, MOCK_UNHEALTHY="*")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("严重错误：回滚失败", result.stderr)
        self.assertEqual(self.state(), ["1-1"])

    def test_homepage_failure_rolls_back(self):
        self.seed()
        for attempt, variable in enumerate(
            ("MOCK_HTTP_FAIL", "MOCK_MISSING_APP", "MOCK_WRONG_IMAGE"), 1
        ):
            with self.subTest(variable=variable):
                result = self.deploy(2, release=f"2-{attempt}", **{variable: image(2)})
                self.assertNotEqual(result.returncode, 0)
                self.assert_old_preserved()

    def test_state_write_failure_rolls_back(self):
        self.seed()
        result = self.deploy(2, MOCK_COMMIT_FAIL="1")
        self.assertNotEqual(result.returncode, 0)
        self.assert_old_preserved()

    # 原子重命名后立即发信号，覆盖成功记录已提交但脚本尚未来得及清除切换标记的窗口。
    def test_signal_after_atomic_commit_keeps_state_and_service_consistent(self):
        self.seed()
        result = self.deploy(2, MOCK_INTERRUPT_COMMIT="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.state(), ["2-1", "1-1"])
        self.assertEqual((self.root / "active").read_text(), image(2))
        self.assertNotIn("回滚成功", result.stderr)

    def test_older_ci_is_skipped(self):
        result = self.deploy(3)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.deploy(2)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("跳过过期 CI", result.stdout)
        self.assertEqual(self.state(), ["3-1"])
        self.assertEqual(len(self.calls("up")), 1)

    def test_history_retains_current_and_two_previous_successes(self):
        for number in range(1, 5):
            result = self.deploy(number)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.state(), ["4-1", "3-1", "2-1"])
        for number in range(2, 5):
            self.assertTrue(
                (self.deploy_root / f"releases/{number}-1/compose.yml").exists()
            )

    def test_duplicate_release_never_overwrites_files(self):
        self.seed()
        result = self.deploy(2, release="1-1")
        self.assertNotEqual(result.returncode, 0)
        self.assert_old_preserved()
        self.assertEqual(
            (self.deploy_root / "releases/1-1/image-ref").read_text().strip(), image(1)
        )

    def test_invalid_inputs_are_rejected_before_docker(self):
        for ref in (
            "learn-vue:latest",
            "example.com/team/app@" + image(1),
            image(1) + "';false",
        ):
            with self.subTest(ref=ref):
                result = self.deploy(ref=ref)
                self.assertNotEqual(result.returncode, 0)
        result = self.deploy(release="../../escape")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "calls").exists())

    # 先计算参数中的哈希，再破坏归档，模拟传输损坏并确认加载前即可拦截。
    def test_archive_checksum_mismatch_never_loads_or_updates(self):
        self.seed()
        command = self.command(2)
        with (self.bundle / "image.tar.gz").open("ab") as archive:
            archive.write(b"corrupted")
        result = subprocess.run(
            command,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("镜像归档校验失败", result.stderr)
        self.assert_old_preserved()
        self.assertEqual((self.root / "loaded").read_text(), image(1))
        self.assertEqual(len(self.calls("up")), 1)

    def test_wrong_loaded_identity_or_platform_never_updates(self):
        self.seed()
        for attempt, variable in enumerate(
            ("MOCK_LOADED_WRONG_ID", "MOCK_WRONG_PLATFORM", "MOCK_INSPECT_FAIL"), 1
        ):
            with self.subTest(variable=variable):
                result = self.deploy(2, release=f"2-{attempt}", **{variable: image(2)})
                self.assertNotEqual(result.returncode, 0)
                self.assert_old_preserved()
        self.assertEqual(len(self.calls("up")), 1)

    def test_invalid_checksum_argument_is_rejected_before_docker(self):
        command = self.command()
        command[-1] = "invalid;checksum"
        result = subprocess.run(
            command,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "calls").exists())

    def test_empty_archive_is_rejected_before_docker(self):
        command = self.command()
        (self.bundle / "image.tar.gz").write_bytes(b"")
        result = subprocess.run(
            command,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("缺少镜像归档", result.stderr)
        self.assertFalse((self.root / "calls").exists())

    def test_server_never_pulls_from_a_registry(self):
        self.seed()
        result = self.deploy(2, MOCK_UNHEALTHY=image(2))
        self.assertNotEqual(result.returncode, 0)
        self.assert_old_preserved()
        self.assertEqual(self.calls("pull"), [])

    def test_lock_timeout_never_updates_service(self):
        self.seed()
        result = self.deploy(2, MOCK_LOCK_BUSY="1")
        self.assertNotEqual(result.returncode, 0)
        self.assert_old_preserved()

    # 等到新镜像进入活动状态再发中断信号，确保验证的是切换期间的恢复逻辑。
    def test_interrupted_update_rolls_back(self):
        self.seed()
        with subprocess.Popen(
            self.command(2),
            env={**self.env, "MOCK_SLOW_UP": image(2)},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        ) as process:
            deadline = time.monotonic() + 5
            while (self.root / "active").read_text() != image(2):
                if process.poll() is not None or time.monotonic() > deadline:
                    self.fail("未进入更新阶段")
                time.sleep(0.01)
            process.send_signal(signal.SIGTERM)
            _, stderr = process.communicate(timeout=5)
        self.assertNotEqual(process.returncode, 0)
        self.assertIn("回滚成功", stderr)
        self.assert_old_preserved()

    # 让版本 2 故意延迟，同时启动版本 3；替身使用真实文件锁验证发布顺序。
    def test_server_lock_serializes_concurrent_updates(self):
        self.seed()
        with subprocess.Popen(
            self.command(2),
            env={**self.env, "MOCK_SLOW_UP": image(2)},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        ) as process:
            deadline = time.monotonic() + 5
            while (self.root / "active").read_text() != image(2):
                if process.poll() is not None or time.monotonic() > deadline:
                    self.fail("未进入并发测试阶段")
                time.sleep(0.01)
            newer = self.deploy(3)
            _, stderr = process.communicate(timeout=5)
        self.assertEqual(process.returncode, 0, stderr)
        self.assertEqual(newer.returncode, 0, newer.stderr)
        self.assertEqual(self.state(), ["3-1", "2-1", "1-1"])
        self.assertEqual((self.root / "active").read_text(), image(3))


if __name__ == "__main__":
    unittest.main()
