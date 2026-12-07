
"""Hugging Face 文档与 Space 提取测试。"""

from __future__ import annotations

import httpx
import pytest

from knowwhere.adapters.article_router import ArticleExtractorRouter
from knowwhere.adapters.hugging_face import HuggingFaceArticleExtractor
from knowwhere.gateway import extract_supported_url

_SPACE = "https://huggingface.co/spaces/huggingface/moe-blogpost"
_METADATA = "https://huggingface.co/api/spaces/huggingface/moe-blogpost"
_HOST = "https://huggingface-moe-blogpost.hf.space"
_PARAGRAPH = "The router selects the experts with a learned routing policy. " * 7


def _space_metadata(host: str = "huggingface-moe-blogpost.hf.space") -> dict[str, object]:
    return {"runtime": {"domains": [{"domain": host, "stage": "READY"}]}}


def test_space_uses_the_runtime_article_instead_of_the_hub_shell() -> None:
    visited = []

    def handler(request: httpx.Request) -> httpx.Response:
        visited.append(str(request.url))
        if str(request.url) == _METADATA:
            return httpx.Response(200, json=_space_metadata())
        assert str(request.url) == f"{_HOST}/"
        return httpx.Response(
            200,
            headers={"Content-Type": "text/html"},
            text=(
                "<title>The Ultimate MoE Training Handbook</title>"
                "<main><nav><p>menu chrome</p></nav><h2>Router</h2>"
                f"<p>{_PARAGRAPH}</p><pre>router = train()</pre></main>"
            ),
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = HuggingFaceArticleExtractor(client).extract(f"{_SPACE}/?share=1#router")

    assert visited == [_METADATA, f"{_HOST}/"]
    assert result.canonical_url == _SPACE
    assert result.platform == "Hugging Face"
    assert result.title == "The Ultimate MoE Training Handbook"
    assert "## Router" in result.body_text
    assert "router = train()" in result.body_text
    assert "menu chrome" not in result.body_text


def test_space_uses_substantive_llms_text_when_static_article_is_missing() -> None:
    markdown = f"# MoE guide\n\n{_PARAGRAPH}\n"

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == _METADATA:
            return httpx.Response(200, json=_space_metadata())
        if request.url.path == "/":
            return httpx.Response(200, headers={"Content-Type": "text/html"}, text="<main></main>")
        assert request.url.path == "/llms.txt"
        return httpx.Response(200, headers={"Content-Type": "text/plain"}, text=markdown)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = HuggingFaceArticleExtractor(client).extract(_SPACE)

    assert result.title == "MoE guide"
    assert result.body_text == markdown.strip()


def test_space_rejects_runtime_hosts_and_redirects_outside_the_strategy() -> None:
    def unexpected_host(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == _METADATA
        return httpx.Response(200, json=_space_metadata("runtime.example.org"))

    with (
        httpx.Client(transport=httpx.MockTransport(unexpected_host)) as client,
        pytest.raises(ValueError, match="公共运行地址"),
    ):
        HuggingFaceArticleExtractor(client).extract(_SPACE)

    def redirected(request: httpx.Request) -> httpx.Response:
        if str(request.url) == _METADATA:
            return httpx.Response(200, json=_space_metadata())
        assert str(request.url) == f"{_HOST}/"
        return httpx.Response(302, headers={"Location": "https://example.org"})

    with (
        httpx.Client(transport=httpx.MockTransport(redirected), follow_redirects=True) as client,
        pytest.raises(httpx.HTTPStatusError),
    ):
        HuggingFaceArticleExtractor(client).extract(_SPACE)


@pytest.mark.parametrize(
    ("path", "class_name"), [("/docs/hub/en/spaces", "prose-doc"), ("/blog/moe", "blog-content")]
)
def test_hub_docs_and_blog_are_supported_by_the_gateway_and_extractor(
    path: str, class_name: str
) -> None:
    url = f"https://huggingface.co{path}"
    assert extract_supported_url(f'{{"text":"归档 {url}。"}}') == url

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == url
        return httpx.Response(
            200,
            text=(
                '<main><h1>Navigation title</h1>'
                f'<div class="{class_name}"><h1>Article title</h1><p>{_PARAGRAPH}</p></div>'
                "</main>"
            ),
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = HuggingFaceArticleExtractor(client).extract(url)

    assert result.title == "Article title"
    assert "Navigation title" not in result.body_text


def test_gateway_matches_space_homepage_but_not_repository_tabs() -> None:
    assert extract_supported_url(f'{{"text":"归档 {_SPACE}。"}}') == _SPACE
    assert extract_supported_url(f'{{"text":"{_SPACE}/tree/main"}}') is None



def test_configured_space_host_keeps_the_original_hub_url() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == f"{_HOST}/"
        return httpx.Response(
            200,
            headers={"Content-Type": "text/html"},
            text=f"<main><h1>MoE handbook</h1><p>{_PARAGRAPH}</p></main>",
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        extractor = HuggingFaceArticleExtractor(
            client, space_hosts={"huggingface/moe-blogpost": "huggingface-moe-blogpost.hf.space"}
        )
        result = extractor.extract(_SPACE)

    assert result.canonical_url == _SPACE
    assert result.title == "MoE handbook"


def test_configured_space_host_must_be_a_public_hf_space_domain() -> None:
    with pytest.raises(ValueError, match="hf.space"):
        HuggingFaceArticleExtractor(space_hosts={"huggingface/moe-blogpost": "localhost"})



def test_direct_space_runtime_url_skips_hub_and_uses_configured_canonical_url() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == f"{_HOST}/"
        return httpx.Response(
            200, headers={"Content-Type": "text/html"},
            text=f"<main><h1>MoE Handbook</h1><p>{_PARAGRAPH}</p></main>",
        )

    assert extract_supported_url(f"{_HOST}/?share=1") == f"{_HOST}/?share=1"
    assert extract_supported_url(f"{_HOST}.example.org/") is None
    assert extract_supported_url(f"{_HOST}/internal") is None
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        plain = HuggingFaceArticleExtractor(client)
        mapped = HuggingFaceArticleExtractor(
            client, space_hosts={"huggingface/moe-blogpost": "huggingface-moe-blogpost.hf.space"},
        )
        assert ArticleExtractorRouter({"huggingface.co": plain}).extract(_HOST).canonical_url == (
            f"{_HOST}/"
        )
        assert ArticleExtractorRouter({"huggingface.co": mapped}).extract(_HOST).canonical_url == (
            _SPACE
        )


def test_hub_network_failure_suggests_using_the_runtime_url() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("unreachable", request=request)

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as client,
        pytest.raises(RuntimeError, match=r"hf\.space"),
    ):
        HuggingFaceArticleExtractor(client).extract(_SPACE)
