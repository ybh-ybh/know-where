
"""从 Hugging Face 提取公开文档、博客和 Space 文章。"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup, Tag

from knowwhere.application.ports import ContentExtractorPort, ExtractionProgress
from knowwhere.domain.models import ContentQuality, ExtractedContent

_HUB = "huggingface.co"
_SEGMENT = r"[A-Za-z0-9_][A-Za-z0-9_.-]*"
_SPACE_PATH = re.compile(rf"/spaces/({_SEGMENT})/({_SEGMENT})/?")
_DOCUMENT_PATH = re.compile(
    rf"/(?:docs/{_SEGMENT}(?:/{_SEGMENT})+|blog/{_SEGMENT}(?:/{_SEGMENT})?)/?"
)
_RUNTIME_HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.hf\.space")
_MAX_RESPONSE_BYTES = 4 * 1024 * 1024
_MIN_BODY_CHARACTERS = 200
_BODY_SELECTORS = {
    "space": ("article", "main", '[role="main"]'),
    "docs": (".prose-doc", "article"),
    "blog": (".blog-content", "article"),
}


def is_space_runtime_host(host: str) -> bool:
    """识别 Hugging Face 托管的单级 Space 运行域名。"""
    return _RUNTIME_HOST.fullmatch(host) is not None


class HuggingFaceArticleExtractor(ContentExtractorPort):
    """提取公开文章正文，Space 运行地址由官方 Hub API 提供。"""

    def __init__(
        self,
        client: httpx.Client | None = None,
        *,
        space_hosts: Mapping[str, str] | None = None,
    ) -> None:
        self._space_hosts = dict(space_hosts or {})
        for repo_id, host in self._space_hosts.items():
            if not _SPACE_PATH.fullmatch(f"/spaces/{repo_id}") or not _RUNTIME_HOST.fullmatch(host):
                raise ValueError("Space 运行地址映射必须使用所有者/仓库名和 *.hf.space 域名")
        self._client = client or httpx.Client(
            timeout=httpx.Timeout(15.0), headers={"User-Agent": "KnowWhere/0.1"}
        )

    def extract(
        self, url: str, progress: ExtractionProgress | None = None
    ) -> ExtractedContent:
        parts = urlsplit(url.strip())
        host = parts.netloc.lower()
        if parts.scheme != "https" or (host != _HUB and not is_space_runtime_host(host)):
            raise ValueError("Hugging Face 提取器只接受官方 Hub 或 Space HTTPS 链接")

        path = parts.path.rstrip("/")
        if is_space_runtime_host(host):
            if parts.path not in {"", "/"}:
                raise ValueError("请发送 Space 运行页的首页地址")
            repo_ids = [
                repo for repo, mapped_host in self._space_hosts.items() if mapped_host == host
            ]
            if len(repo_ids) == 1:
                repo = repo_ids[0]
                content_id = f"spaces/{repo}"
                canonical_url = f"https://{_HUB}/{content_id}"
                owner = repo.split("/", 1)[0]
            else:
                content_id = f"space-runtime/{host}"
                canonical_url = f"https://{host}/"
                owner = ""
            title, body, author = self._extract_space_page(host, owner)
        else:
            canonical_url = f"https://{_HUB}{path}"
            content_id = path.lstrip("/")
            space = _SPACE_PATH.fullmatch(path)
            if space is not None:
                owner, name = space.groups()
                host = self._space_hosts.get(f"{owner}/{name}") or self._resolve_space_host(
                    owner, name
                )
                title, body, author = self._extract_space_page(host, owner)
            elif _DOCUMENT_PATH.fullmatch(path):
                kind = path.split("/")[1]
                page, _ = self._download(canonical_url)
                title, body, author = self._read_html(page, kind)
            else:
                raise ValueError("只支持 Hugging Face 文档、博客和公开 Space 主页")

        if not title or len(body) < _MIN_BODY_CHARACTERS:
            raise ValueError("Hugging Face 页面未提供可归档的文章正文")
        return ExtractedContent(
            source_url=url,
            canonical_url=canonical_url,
            platform="Hugging Face",
            title=title,
            author=author or None,
            body_text=body,
            published_at=None,
            quality=ContentQuality.FULL,
            platform_content_id=content_id,
        )

    def _extract_space_page(self, host: str, owner: str) -> tuple[str, str, str]:
        page, media_type = self._download(f"https://{host}/")
        title, body, author = (
            self._read_html(page, "space") if media_type == "text/html" else ("", "", "")
        )
        if len(body) < _MIN_BODY_CHARACTERS:
            markdown = self._space_markdown(host)
            body = markdown or body
            if not title and markdown:
                title = markdown.splitlines()[0].lstrip("# ").strip()
        return title, body, author or owner

    def _resolve_space_host(self, owner: str, name: str) -> str:
        try:
            metadata_bytes, _ = self._download(f"https://{_HUB}/api/spaces/{owner}/{name}")
        except (httpx.ConnectError, httpx.TimeoutException) as error:
            raise RuntimeError(
                "无法连接 Hugging Face Hub API，请发送 Space 的 https://*.hf.space/ 运行页地址，"
                "或在 KW_HUGGING_FACE_SPACE_HOSTS 中配置官方运行域名"
            ) from error
        metadata = json.loads(metadata_bytes)
        if metadata.get("private") or metadata.get("gated"):
            raise ValueError("只支持公开且无需申请访问的 Hugging Face Space")
        domains = (metadata.get("runtime") or {}).get("domains") or []
        host = next(
            (
                domain["domain"]
                for domain in domains
                if domain.get("stage") == "READY"
                and _RUNTIME_HOST.fullmatch(domain.get("domain", ""))
            ),
            None,
        )
        if host is None:
            raise ValueError("Hugging Face Space 没有可用的公共运行地址")
        return str(host)

    def _space_markdown(self, host: str) -> str:
        try:
            payload, media_type = self._download(f"https://{host}/llms.txt")
        except httpx.HTTPStatusError as error:
            if error.response.status_code == 404:
                return ""
            raise
        if media_type not in {"text/plain", "text/markdown"}:
            return ""
        text = payload.decode("utf-8-sig").strip()
        # llms.txt 也可只是文档目录。正文回退要求存在实质性文字段落。
        prose = " ".join(
            line.strip()
            for line in text.splitlines()
            if not line.lstrip().startswith(("#", "-", "*", ">", "["))
        ).strip()
        if len(prose) < _MIN_BODY_CHARACTERS:
            return ""
        return text

    def _download(self, url: str) -> tuple[bytes, str]:
        with self._client.stream("GET", url, follow_redirects=False) as response:
            response.raise_for_status()
            body = bytearray()
            for chunk in response.iter_bytes():
                if len(body) + len(chunk) > _MAX_RESPONSE_BYTES:
                    raise ValueError("Hugging Face 响应超过正文大小上限")
                body.extend(chunk)
            media_type = response.headers.get("content-type", "").split(";", 1)[0].lower()
            return bytes(body), media_type

    @classmethod
    def _read_html(cls, page: bytes, kind: str) -> tuple[str, str, str]:
        soup = BeautifulSoup(page, "lxml", from_encoding="utf-8")
        metadata = soup.find("meta", attrs={"name": "author"})
        author = str(metadata.get("content", "")).strip() if isinstance(metadata, Tag) else ""
        for selector in _BODY_SELECTORS[kind]:
            roots = soup.select(selector)
            if not roots:
                continue
            root = max(roots, key=lambda node: len(node.get_text(" ", strip=True)))
            body = cls._html_body(root)
            if len(body) < _MIN_BODY_CHARACTERS:
                continue
            heading = root.find("h1") or soup.find("h1") or soup.find("title")
            title = heading.get_text(" ", strip=True) if isinstance(heading, Tag) else ""
            return title, body, author
        return "", "", ""

    @staticmethod
    def _html_body(root: Tag) -> str:
        for node in root.select("script, style, noscript, svg, nav, aside, button, [hidden]"):
            node.decompose()
        blocks = []
        for node in root.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "pre", "tr"]):
            if node.find_parent(["li", "pre", "tr"]) is not None:
                continue
            text = node.get_text(" ", strip=True)
            if not text:
                continue
            if node.name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
                text = "#" * int(node.name[1]) + " " + text
            elif node.name == "li":
                text = "- " + text
            elif node.name == "pre":
                text = "\x60\x60\x60\n" + node.get_text().strip("\n") + "\n\x60\x60\x60"
            blocks.append(text)
        return "\n\n".join(blocks)
