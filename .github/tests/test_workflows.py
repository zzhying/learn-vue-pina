"""对发布门禁的真实表达式与关键产物绑定做回归检查。"""

import itertools
from pathlib import Path
import re
import unittest

WORKFLOWS = Path(__file__).resolve().parents[1] / "workflows"


class WorkflowTests(unittest.TestCase):
    def test_gate_matrix(self):
        workflow = (WORKFLOWS / "deploy.yml").read_text()
        expression = workflow.split("    if: >-\n", 1)[1].split("    runs-on:", 1)[0]
        fields = {
            "github.event.workflow_run.conclusion": "conclusion",
            "github.event.workflow_run.head_branch": "branch",
            "github.event.workflow_run.head_repository.full_name": "source_repo",
            "github.event.workflow_run.event": "event",
            "github.repository": "repo",
        }
        for field, name in fields.items():
            expression = expression.replace(field, name)
        expression = (
            " ".join(expression.split()).replace("&&", "and").replace("||", "or")
        )
        for conclusion, branch, source_repo, event in itertools.product(
            ("success", "failure", "cancelled", "skipped"),
            ("main", "feature"),
            ("owner/repo", "fork/repo"),
            ("push", "workflow_dispatch", "pull_request"),
        ):
            with self.subTest(
                conclusion=conclusion, branch=branch, source=source_repo, event=event
            ):
                context = dict(
                    conclusion=conclusion,
                    branch=branch,
                    source_repo=source_repo,
                    event=event,
                    repo="owner/repo",
                )
                actual = eval(expression, {"__builtins__": {}}, context)
                expected = (
                    conclusion == "success"
                    and branch == "main"
                    and source_repo == "owner/repo"
                    and event in {"push", "workflow_dispatch"}
                )
                self.assertEqual(actual, expected)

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
        self.assertIn('-C "$GITHUB_WORKSPACE/image-bundle" image.tar.gz', workflow)
        self.assertIn("needs: image", workflow)
        self.assertIn("IMAGE_REF: ${{ needs.image.outputs.image-ref }}", workflow)
        self.assertIn("StrictHostKeyChecking=yes", workflow)
        self.assertIn("cancel-in-progress: false", workflow)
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
        for line in workflow.splitlines():
            if "uses:" in line:
                self.assertRegex(line, r"uses: [\w/-]+@[a-f0-9]{40}(?:\s|$)")

    def test_ci_validates_container_before_uploading_dist(self):
        workflow = (WORKFLOWS / "ci.yml").read_text()
        self.assertIn("pnpm build-only --base=/", workflow)
        self.assertIn("python3 -B -m unittest discover", workflow)
        self.assertLess(
            workflow.index("smoke-test.sh learn-vue:ci"),
            workflow.index("name: Upload build artifact"),
        )
        self.assertIn("needs: [lint, typecheck, test, build]", workflow)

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
        self.assertLess(script.index("loaded_id="), script.index("changing=1"))
        self.assertEqual(script.count("up -d --no-build --pull never web"), 2)

    def test_docker_base_image_is_digest_pinned(self):
        dockerfile = (WORKFLOWS.parents[1] / "Dockerfile").read_text()
        self.assertTrue(
            re.search(
                r"^FROM nginx:[\w.-]+@sha256:[a-f0-9]{64}$", dockerfile, re.MULTILINE
            )
        )
        self.assertNotIn("pnpm", dockerfile)


if __name__ == "__main__":
    unittest.main()
