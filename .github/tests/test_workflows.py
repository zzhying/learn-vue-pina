"""对发布门禁的真实表达式与关键产物绑定做回归检查。"""

import io
import itertools
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest.mock import patch

WORKFLOWS = Path(__file__).resolve().parents[1] / "workflows"


class WorkflowTests(unittest.TestCase):
    def test_gate_matrix(self):
        workflow = (WORKFLOWS / "deploy.yml").read_text()
        # 直接提取 image job 的真实条件，避免测试只验证一份手写的门禁副本。
        # 此处依赖折叠块和后续 runs-on 的文本布局；调整 YAML 写法时需同步检查提取方式。
        expression = workflow.split("    if: >-\n", 1)[1].split("    runs-on:", 1)[0]
        fields = {
            "github.event.workflow_run.conclusion": "conclusion",
            "github.event.workflow_run.head_branch": "branch",
            "github.event.workflow_run.head_repository.full_name": "source_repo",
            "github.event.workflow_run.event": "event",
            "github.repository": "repo",
        }
        # 仅转换当前表达式用到的字段名与布尔运算符，不是通用的 Actions 表达式解释器。
        for field, name in fields.items():
            expression = expression.replace(field, name)
        expression = (
            " ".join(expression.split()).replace("&&", "and").replace("||", "or")
        )
        # 穷举 48 种结果、分支、仓库和事件组合，确认只有受信任的成功主干 CI 能发布。
        for conclusion, branch, source_repo, event in itertools.product(
            ("success", "failure", "cancelled", "skipped"),
            ("main", "feature"),
            ("owner/repo", "fork/repo"),
            ("push", "workflow_dispatch", "pull_request"),
        ):
            with self.subTest(
                conclusion=conclusion, branch=branch, source=source_repo, event=event
            ):
                context = {
                    "conclusion": conclusion,
                    "branch": branch,
                    "source_repo": source_repo,
                    "event": event,
                    "repo": "owner/repo",
                }
                actual = eval(expression, {"__builtins__": {}}, context)
                expected = (
                    conclusion == "success"
                    and branch == "main"
                    and source_repo == "owner/repo"
                    and event in {"push", "workflow_dispatch"}
                )
                self.assertEqual(actual, expected)

    # 静态约束覆盖源码到归档的绑定与 SSH 安全设置，不替代真实 GitHub/SSH 集成测试。
    def test_cd_binds_source_artifact_archive_and_image_id(self):
        workflow = (WORKFLOWS / "deploy.yml").read_text()
        self.assertEqual(
            workflow.count("ref: ${{ github.event.workflow_run.head_sha }}"), 2
        )
        self.assertIn("run-id: ${{ github.event.workflow_run.id }}", workflow)
        self.assertIn("docker build --platform linux/amd64", workflow)
        self.assertIn("artifact-ids: ${{ needs.image.outputs.artifact-id }}", workflow)
        self.assertIn(
            "ARCHIVE_SHA256: ${{ needs.image.outputs.archive-sha256 }}", workflow
        )
        self.assertIn('docker save "$tag" | gzip -1', workflow)
        self.assertIn("sha256sum --check --strict", workflow)
        self.assertIn("docker load --input image-bundle/image.tar.gz", workflow)
        self.assertIn("--probe %q", workflow)
        self.assertIn('case "$delivery_mode" in', workflow)
        self.assertIn("sys.stdout.buffer.write(chunk)", workflow)
        self.assertIn("file=sys.stderr, flush=True", workflow)
        self.assertIn("$GITHUB_WORKSPACE/image-bundle/image.tar.gz", workflow)
        self.assertIn("needs: image", workflow)
        self.assertIn("IMAGE_REF: ${{ needs.image.outputs.image-ref }}", workflow)
        self.assertIn("StrictHostKeyChecking=yes", workflow)
        self.assertIn("cancel-in-progress: false", workflow)
        # 防止发布链路重新引入旧 Pages/镜像仓库流程、过大权限或不安全的主机校验。
        for forbidden in (
            "pages: write",
            "id-token: write",
            "deploy-pages",
            "github-pages",
            "StrictHostKeyChecking=no",
            "TCR_",
            "tcr-publish",
            "docker/login-action",
            "docker push",
            "docker pull",
        ):
            self.assertNotIn(forbidden, workflow)
        # 发布涉及生产权限，第三方 Action 必须固定到完整提交 SHA。
        for line in workflow.splitlines():
            if "uses:" in line:
                self.assertRegex(line, r"uses: [\w/-]+@[a-f0-9]{40}(?:\s|$)")

    # 除了检查步骤存在，还验证镜像冒烟检查发生在 dist 上传之前。
    def test_ci_validates_container_before_uploading_dist(self):
        workflow = (WORKFLOWS / "ci.yml").read_text()
        self.assertIn("pnpm build-only --base=/", workflow)
        self.assertIn("python3 -B -m unittest discover", workflow)
        self.assertLess(
            workflow.index("smoke-test.sh learn-vue:ci"),
            workflow.index("name: Upload build artifact"),
        )
        self.assertIn("needs: [lint, typecheck, test, build]", workflow)

    # 同时检查 Compose 与脚本：先验归档、再加载和校验镜像身份，最后才进入切换阶段。
    def test_deployment_uses_only_local_images(self):
        root = WORKFLOWS.parents[1]
        compose = (root / "deploy/compose.yml").read_text()
        script = (root / ".github/scripts/deploy.sh").read_text()
        self.assertIn("pull_policy: never", compose)
        self.assertNotIn('compose "$release_dir" pull', script)
        self.assertIn('docker load --input "$bundle_dir/image.tar.gz"', script)
        self.assertIn("{{.Image}}", script)
        self.assertLess(
            script.index("actual_checksum="), script.index("docker load --input")
        )
        self.assertLess(script.index("\nverify_image\n"), script.index("changing=1"))
        self.assertEqual(script.count("up -d --no-build --pull never web"), 2)

    # 固定基础镜像内容，并确认 Dockerfile 只打包现成产物，不重复执行前端依赖安装。
    def test_docker_base_image_is_digest_pinned(self):
        dockerfile = (WORKFLOWS.parents[1] / "Dockerfile").read_text()
        self.assertTrue(
            re.search(
                r"^FROM nginx:[\w.-]+@sha256:[a-f0-9]{64}$", dockerfile, re.MULTILINE
            )
        )
        self.assertNotIn("pnpm", dockerfile)


# 执行 YAML 中真实的 SSH 发布步骤，只替换 gh/ssh，不接触 GitHub 或生产服务器。
MOCK_SSH_COMMAND = r"""
import io
import json
import os
from pathlib import Path
import shlex
import sys
import tarfile

root = Path(os.environ["MOCK_SSH_ROOT"])
if Path(sys.argv[0]).name == "gh":
    counter = root / "gh-count"
    count = int(counter.read_text()) + 1
    counter.write_text(str(count))
    if os.environ.get("MOCK_GH_FAIL") == str(count):
        sys.exit(31)
    print("b" * 40 if os.environ.get("MOCK_STALE_AT") == str(count) else os.environ["SOURCE_SHA"])
    sys.exit(0)

command = sys.argv[-1]
if "--probe" in command:
    phase = "probe"
elif "tar -xf" in command:
    phase = "config"
elif "image.tar.gz.part" in command:
    phase = "archive"
else:
    phase = "deploy"
with (root / "calls").open("a") as log:
    log.write(json.dumps({"phase": phase, "command": command}) + "\n")
if phase == "config":
    with tarfile.open(fileobj=io.BytesIO(sys.stdin.buffer.read())) as bundle:
        (root / "config-files").write_text(json.dumps(bundle.getnames()))
if phase == "archive":
    (root / "received").write_bytes(sys.stdin.buffer.read())
if os.environ.get("MOCK_SSH_FAIL") == phase:
    sys.exit(42)
if phase == "probe":
    print(os.environ.get("MOCK_PROBE_RESULT", "archive"))
if phase == "deploy":
    mode = shlex.split(command)[-1]
    if mode not in ("archive", "cached"):
        sys.exit(98)
    print("远端部署完成")
"""


class SSHWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="learn-vue-ssh-test ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.workspace = self.root / "workspace"
        self.runner_temp = self.root / "runner"
        self.runner_temp.mkdir()
        binary_dir = self.root / "bin"
        binary_dir.mkdir()
        for name in ("gh", "ssh"):
            path = binary_dir / name
            path.write_text(f"#!{sys.executable}\n" + MOCK_SSH_COMMAND)
            path.chmod(0o755)
        # 使用同一解释器，避免本地与 Actions 的 python3 路径差异影响测试。
        (binary_dir / "python3").symlink_to(sys.executable)
        for name in (".github/scripts/deploy.sh", "deploy/compose.yml"):
            target = self.workspace / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(WORKFLOWS.parents[1] / name, target)
        self.archive = self.workspace / "image-bundle/image.tar.gz"
        self.archive.parent.mkdir()
        self.payload = bytes(range(256)) * 4096
        self.archive.write_bytes(self.payload)
        workflow = (WORKFLOWS / "deploy.yml").read_text()
        step = workflow.split("      - name: Deploy immutable image over SSH\n", 1)[1]
        self.script = textwrap.dedent(step.split("        run: |\n", 1)[1])
        self.env = {
            **os.environ,
            "PATH": f"{binary_dir}{os.pathsep}{os.environ['PATH']}",
            "MOCK_SSH_ROOT": str(self.root),
            # macOS 的 tar 默认附带 AppleDouble 元数据，禁用后与 Linux runner 一致。
            "COPYFILE_DISABLE": "1",
            "GITHUB_WORKSPACE": str(self.workspace),
            "RUNNER_TEMP": str(self.runner_temp),
            "GITHUB_STEP_SUMMARY": str(self.root / "summary"),
            "GITHUB_REPOSITORY": "owner/repo",
            "SOURCE_SHA": "a" * 40,
            "CI_RUN_NUMBER": "1",
            "RELEASE_ID": "1-2",
            "IMAGE_REF": "sha256:" + "c" * 64,
            "ARCHIVE_SHA256": "d" * 64,
            "SSH_HOST": "example.invalid",
            "SSH_PORT": "22",
            "SSH_USER": "deployer",
            "SSH_PRIVATE_KEY": "test-only-private-key",
            "SSH_KNOWN_HOSTS": "test-only-known-hosts",
        }

    def run_step(self, **environment):
        for name, content in (("gh-count", "0"), ("calls", ""), ("summary", "")):
            (self.root / name).write_text(content)
        result = subprocess.run(
            [
                "bash",
                "--noprofile",
                "--norc",
                "-e",
                "-o",
                "pipefail",
                "-c",
                self.script,
            ],
            env={**self.env, **environment},
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(list(self.runner_temp.iterdir()), [], "SSH 临时凭据必须被清理")
        self.assertNotIn(self.env["SSH_PRIVATE_KEY"], result.stdout + result.stderr)
        return result

    def calls(self):
        return [
            json.loads(line) for line in (self.root / "calls").read_text().splitlines()
        ]

    def summary(self):
        return (self.root / "summary").read_text()

    def test_cache_miss_uploads_exact_bytes_with_progress_and_timings(self):
        result = self.run_step()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(
            [call["phase"] for call in self.calls()],
            ["config", "probe", "archive", "deploy"],
        )
        self.assertEqual((self.root / "received").read_bytes(), self.payload)
        self.assertEqual(
            json.loads((self.root / "config-files").read_text()),
            ["deploy.sh", "compose.yml"],
        )
        self.assertIn("0.0%", result.stderr)
        self.assertIn("100.0%", result.stderr)
        self.assertIn("MiB/s", result.stderr)
        self.assertIn("预计剩余", result.stderr)
        self.assertRegex(self.summary(), r"\| 上传镜像归档 \| \d+s \| 0 \|")
        self.assertIn("镜像交付模式：archive", self.summary())
        self.assertIn("SSH 发布总耗时", self.summary())
        self.assertEqual(shlex.split(self.calls()[-1]["command"])[-1], "archive")

    def test_progress_is_periodic_and_never_written_into_payload(self):
        code = self.script.split("python3 -c '\n", 1)[1].split(
            '\n\' "$GITHUB_WORKSPACE/image-bundle/image.tar.gz"', 1
        )[0]
        output = io.BytesIO()
        errors = io.StringIO()
        with (
            patch("sys.argv", ["upload", str(self.archive)]),
            patch("sys.stdout", io.TextIOWrapper(output)),
            patch("sys.stderr", errors),
            patch("time.monotonic", side_effect=[0, 6, 12, 18, 24]),
        ):
            # 仅执行从仓库工作流提取的上传代码，不执行外部输入。
            exec(compile(code, "<workflow-upload>", "exec"), {})  # noqa: S102
            self.assertEqual(output.getvalue(), self.payload)
        for percent in ("0.0%", "25.0%", "50.0%", "75.0%", "100.0%"):
            self.assertIn(percent, errors.getvalue())

    def test_cache_hit_never_reads_or_transfers_archive_but_still_deploys(self):
        self.archive.unlink()
        result = self.run_step(MOCK_PROBE_RESULT="cached")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(
            [call["phase"] for call in self.calls()], ["config", "probe", "deploy"]
        )
        self.assertFalse((self.root / "received").exists())
        self.assertNotIn("[上传]", result.stderr)
        self.assertIn("镜像交付模式：cached", self.summary())
        self.assertEqual(shlex.split(self.calls()[-1]["command"])[-1], "cached")
        self.assertEqual((self.root / "gh-count").read_text(), "2")

    def test_probe_failure_never_falls_back_to_upload_or_deploy(self):
        result = self.run_step(MOCK_SSH_FAIL="probe")
        self.assertEqual(result.returncode, 42, result.stdout + result.stderr)
        self.assertEqual([call["phase"] for call in self.calls()], ["config", "probe"])
        self.assertRegex(self.summary(), r"\| 探测远端镜像 \| \d+s \| 42 \|")
        self.assertNotIn("发布完成", self.summary())

    def test_configuration_upload_failure_stops_before_probe(self):
        result = self.run_step(MOCK_SSH_FAIL="config")
        self.assertEqual(result.returncode, 42, result.stdout + result.stderr)
        self.assertEqual([call["phase"] for call in self.calls()], ["config"])
        self.assertNotIn("发布完成", self.summary())

    def test_github_api_failures_do_not_deploy_or_report_success(self):
        for request_number in ("1", "2"):
            with self.subTest(request_number=request_number):
                result = self.run_step(MOCK_GH_FAIL=request_number)
                self.assertEqual(result.returncode, 31, result.stdout + result.stderr)
                self.assertNotIn("deploy", [call["phase"] for call in self.calls()])
                self.assertNotIn("发布完成", self.summary())

    def test_invalid_probe_response_fails_closed(self):
        result = self.run_step(MOCK_PROBE_RESULT="unexpected")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual([call["phase"] for call in self.calls()], ["config", "probe"])
        self.assertNotIn("发布完成", self.summary())

    def test_upload_failure_preserves_exit_status_and_never_deploys(self):
        result = self.run_step(MOCK_SSH_FAIL="archive")
        self.assertEqual(result.returncode, 42, result.stdout + result.stderr)
        self.assertEqual(
            [call["phase"] for call in self.calls()], ["config", "probe", "archive"]
        )
        self.assertRegex(self.summary(), r"\| 上传镜像归档 \| \d+s \| 42 \|")
        self.assertNotIn("远端已接收", result.stdout)
        self.assertNotIn("发布完成", self.summary())

    def test_empty_archive_producer_failure_is_not_hidden_by_ssh_success(self):
        self.archive.write_bytes(b"")
        result = self.run_step()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("deploy", [call["phase"] for call in self.calls()])
        self.assertNotIn("发布完成", self.summary())

    def test_remote_failure_remains_failed_for_cached_and_archive_modes(self):
        for mode in ("cached", "archive"):
            with self.subTest(mode=mode):
                result = self.run_step(MOCK_PROBE_RESULT=mode, MOCK_SSH_FAIL="deploy")
                self.assertEqual(result.returncode, 42, result.stdout + result.stderr)
                self.assertNotIn("发布完成", self.summary())
                self.assertRegex(self.summary(), r"远端部署.*\| \d+s \| 42 \|")

    def test_stale_main_is_checked_before_upload_and_again_before_deploy(self):
        result = self.run_step(MOCK_STALE_AT="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [])
        for mode in ("cached", "archive"):
            with self.subTest(mode=mode):
                result = self.run_step(MOCK_PROBE_RESULT=mode, MOCK_STALE_AT="2")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn("deploy", [call["phase"] for call in self.calls()])
                self.assertIn("跳过发布", self.summary())
                self.assertNotIn("发布完成", self.summary())


if __name__ == "__main__":
    unittest.main()
