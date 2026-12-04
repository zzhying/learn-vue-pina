#!/usr/bin/env python3
"""验证部署镜像的根路径资源、SPA 回退及缓存策略，不依赖第三方包。"""

import sys
from html.parser import HTMLParser
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
from urllib.request import ProxyHandler, build_opener


class Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = set()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "script" and values.get("src"):
            self.paths.add(values["src"])
        if tag == "link" and values.get("rel") in {
            "stylesheet",
            "modulepreload",
            "icon",
        }:
            if values.get("href"):
                self.paths.add(values["href"])


def check_site(base_url):
    parsed = urlsplit(base_url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or parsed.path not in {"", "/"}
    ):
        raise ValueError("必须提供站点根 URL")
    base_url = base_url.rstrip("/") + "/"
    opener = build_opener(ProxyHandler({}))

    def request(path, expected=200):
        try:
            response = opener.open(urljoin(base_url, path), timeout=5)
        except HTTPError as error:
            response = error
        with response:
            body = response.read()
            if response.status != expected:
                raise RuntimeError(f"{path} 返回 {response.status}，预期 {expected}")
            return body, response.headers

    health, _ = request("/healthz")
    if health.strip() != b"ok":
        raise RuntimeError("健康端点响应错误")
    home, headers = request("/")
    if b'id="app"' not in home or b"/learn-vue-pina/" in home:
        raise RuntimeError("首页缺少 Vue 挂载节点，或仍引用旧 Pages 路径")
    if "no-store" not in headers.get("Cache-Control", ""):
        raise RuntimeError("首页必须禁止缓存")
    index, headers = request("/index.html")
    if index != home or "no-store" not in headers.get("Cache-Control", ""):
        raise RuntimeError("index.html 内容或缓存策略错误")

    assets = Assets()
    assets.feed(home.decode("utf-8"))
    if not any(
        path.startswith("/assets/") and path.endswith(".js") for path in assets.paths
    ):
        raise RuntimeError("首页没有根路径的构建后 JS 资源")
    for path in sorted(assets.paths):
        if not path.startswith("/") or path.startswith("//"):
            raise RuntimeError(f"资源不是本站根路径：{path}")
        body, headers = request(path)
        if not body or "text/html" in headers.get("Content-Type", ""):
            raise RuntimeError(f"资源为空或错误地返回了 HTML：{path}")
        if path.startswith("/assets/") and "immutable" not in headers.get(
            "Cache-Control", ""
        ):
            raise RuntimeError(f"哈希资源缺少长期缓存策略：{path}")

    fallback, _ = request("/__deployment_probe__/client-route")
    if fallback != home:
        raise RuntimeError("SPA 回退没有返回首页")
    for path in (
        "/assets/__deployment_missing__.js",
        "/__deployment_missing__.js",
        "/__deployment_missing__.css",
    ):
        request(path, expected=404)
    print("镜像检查通过：首页、资源、健康端点、SPA 回退、404 和缓存策略")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("用法：python3 check-site.py http://127.0.0.1:端口")
    check_site(sys.argv[1])
