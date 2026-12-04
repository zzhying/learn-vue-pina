"""验证 HTTP 冒烟检查本身可以发现资源路径、缓存和 SPA 配置错误。"""

import importlib.util
import io
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
import unittest
from unittest.mock import patch

# 文件名包含连字符，按路径加载脚本模块，直接测试生产使用的检查函数。
SCRIPT = Path(__file__).resolve().parents[1] / "scripts/check-site.py"
SPEC = importlib.util.spec_from_file_location("check_site", SCRIPT)
SITE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SITE)


# BytesIO 提供 read 和上下文管理器接口，再补充 urllib 响应需要的状态码与响应头。
class Response(io.BytesIO):
    def __init__(self, body, headers):
        super().__init__(body)
        self.status = 200
        self.headers = headers


class SiteTests(unittest.TestCase):
    def setUp(self):
        # 默认响应模拟根路径部署的健康站点；各失败用例只修改相关路径或响应头。
        home = b'<div id="app"></div><script type="module" src="/assets/index-abc123.js"></script>'
        html_headers = {"Content-Type": "text/html", "Cache-Control": "no-store"}
        self.responses = {
            "/": (home, html_headers),
            "/index.html": (home, html_headers),
            "/healthz": (b"ok\n", {"Content-Type": "text/plain"}),
            "/assets/index-abc123.js": (
                b"console.log(1)",
                {
                    "Content-Type": "application/javascript",
                    "Cache-Control": "public, max-age=31536000, immutable",
                },
            ),
            "/__deployment_probe__/client-route": (home, html_headers),
        }
        # 替换网络入口，保留真实检查逻辑；所有请求都由内存响应处理，不开启 HTTP 服务。
        self.opener_patch = patch.object(SITE, "build_opener")
        self.opener = self.opener_patch.start().return_value
        self.opener.open.side_effect = self.open
        self.addCleanup(self.opener_patch.stop)

    def open(self, url, timeout):
        self.assertEqual(timeout, 5)
        path = urlsplit(url).path
        # 模拟 urllib 对缺失资源抛出 HTTPError，而非直接返回普通响应的行为。
        if path not in self.responses:
            raise HTTPError(url, 404, "not found", {}, io.BytesIO(b"not found"))
        return Response(*self.responses[path])

    def test_valid_root_site(self):
        SITE.check_site("http://127.0.0.1:8080")

    def test_old_pages_prefix_is_rejected(self):
        home, headers = self.responses["/"]
        self.responses["/"] = (
            home.replace(b"/assets/", b"/learn-vue-pina/assets/"),
            headers,
        )
        with self.assertRaisesRegex(RuntimeError, "旧 Pages"):
            SITE.check_site("http://127.0.0.1")

    def test_missing_asset_is_rejected(self):
        del self.responses["/assets/index-abc123.js"]
        with self.assertRaisesRegex(RuntimeError, "404"):
            SITE.check_site("http://127.0.0.1")

    def test_asset_returning_html_is_rejected(self):
        self.responses["/assets/index-abc123.js"] = self.responses["/"]
        with self.assertRaisesRegex(RuntimeError, "HTML"):
            SITE.check_site("http://127.0.0.1")

    # 专门区分客户端路由回退和静态资源 404，防止 Nginx 对缺失脚本返回首页。
    def test_missing_javascript_must_not_use_spa_fallback(self):
        self.responses["/assets/__deployment_missing__.js"] = self.responses["/"]
        with self.assertRaisesRegex(RuntimeError, "预期 404"):
            SITE.check_site("http://127.0.0.1")

    def test_wrong_fallback_is_rejected(self):
        self.responses["/__deployment_probe__/client-route"] = (b"welcome", {})
        with self.assertRaisesRegex(RuntimeError, "SPA 回退"):
            SITE.check_site("http://127.0.0.1")

    def test_caching_homepage_is_rejected(self):
        home, _ = self.responses["/"]
        self.responses["/"] = (home, {"Cache-Control": "max-age=3600"})
        with self.assertRaisesRegex(RuntimeError, "禁止缓存"):
            SITE.check_site("http://127.0.0.1")

    def test_non_root_url_is_rejected(self):
        with self.assertRaises(ValueError):
            SITE.check_site("http://127.0.0.1/learn-vue-pina/")


if __name__ == "__main__":
    unittest.main()
