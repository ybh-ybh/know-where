"""配置兼容性测试。"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from knowwhere.config import AppSettings, TencentCloudSettings, XiaohongshuSettings

# 配置加载器识别的变量名，测试时先清除宿主机覆盖。
CONFIG_KEYS = (
    "KW_DATABASE_URL",
    "KW_FEISHU_APP_ID",
    "KW_FEISHU_APP_SECRET",
    "KW_LLM_API_KEY",
    "KW_LLM_BASE_URL",
    "KW_LLM_MODEL",
    "KW_LLM_TIMEOUT_SECONDS",
    "KW_LLM_THINKING_MODE",
    "KW_TENCENTCLOUD_APP_ID",
    "KW_TENCENTCLOUD_SECRET_ID",
    "KW_TENCENTCLOUD_SECRET_KEY",
    "KW_COS_REGION",
    "KW_COS_BUCKET",
    "KW_COS_PREFIX",
    "KW_COS_PRESIGNED_URL_TTL_SECONDS",
    "KW_TENCENT_ASR_ENGINE_MODEL_TYPE",
    "KW_TENCENT_ASR_POLL_INTERVAL_SECONDS",
    "KW_TENCENT_ASR_MAX_WAIT_SECONDS",
    "KW_ASR_PROVIDER",
    "KW_TEMP_STORAGE_PROVIDER",
    "KW_TEMP_LOCAL_ROOT",
    "KW_TEMP_DELETE_AFTER_PROCESS",
    "KW_FASTER_WHISPER_MODEL",
    "KW_FASTER_WHISPER_MODEL_DIR",
    "KW_FASTER_WHISPER_DEVICE",
    "KW_FASTER_WHISPER_COMPUTE_TYPE",
    "KW_FASTER_WHISPER_LANGUAGE",
    "KW_FASTER_WHISPER_VAD_FILTER",
    "KW_FASTER_WHISPER_BEAM_SIZE",
    "KW_FASTER_WHISPER_CPU_THREADS",
    "KW_FASTER_WHISPER_ALLOW_MODEL_DOWNLOAD",
    "KW_VISION_PROVIDER",
    "KW_TESSERACT_LANGUAGES",
    "KW_TESSERACT_TIMEOUT_SECONDS",
    "KW_TESSERACT_PATH",
    "KW_VISION_API_KEY",
    "KW_VISION_BASE_URL",
    "KW_VISION_MODEL",
    "KW_VISION_TIMEOUT_SECONDS",
    "KW_VISION_THINKING_MODE",
    "KW_DOUYIN_REQUEST_TIMEOUT_SECONDS",
    "KW_DOUYIN_MAX_IMAGE_BYTES",
    "KW_DOUYIN_MAX_VIDEO_BYTES",
    "KW_DOUYIN_MAX_IMAGES",
    "KW_XIAOHONGSHU_REQUEST_TIMEOUT_SECONDS",
    "KW_XIAOHONGSHU_COOKIE",
    "KW_XIAOHONGSHU_MAX_IMAGE_BYTES",
    "KW_XIAOHONGSHU_MAX_VIDEO_BYTES",
    "KW_XIAOHONGSHU_MAX_IMAGES",
    "KW_BILIBILI_REQUEST_TIMEOUT_SECONDS",
    "KW_BILIBILI_MAX_AUDIO_BYTES",
    "KW_FFMPEG_PATH",
)


# 外部配置可能把纯数字 AppId 作为整数传入，运行时应安全规范化。
def test_numeric_tencent_app_id_is_normalized() -> None:
    """验证腾讯云数字 AppId。"""

    # 最小腾讯云配置。
    settings = TencentCloudSettings.model_validate(
        {
            "app_id": 1234567890,
            "secret_id": "test-id",
            "secret_key": "test-key",
            "cos": {
                "region": "ap-shanghai",
                "bucket": "test-1234567890",
                "prefix": "knowwhere-temp/",
            },
        }
    )

    assert settings.app_id == "1234567890"


# .env 使用通用 LLM 变量且允许文章 MVP 不配置腾讯云。
def test_env_file_loads_generic_llm_without_tencentcloud(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证扁平环境变量配置。"""

    for key in CONFIG_KEYS:
        monkeypatch.delenv(key, raising=False)
    # 临时环境文件。
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            (
                "KW_FEISHU_APP_ID=cli_test",
                "KW_FEISHU_APP_SECRET=feishu-secret",
                "KW_LLM_API_KEY=llm-secret",
                "KW_LLM_BASE_URL=https://llm.example/v1",
                "KW_LLM_MODEL=test-model",
                "KW_LLM_TIMEOUT_SECONDS=120",
                "KW_DATABASE_URL=postgresql+psycopg://localhost/knowwhere",
            )
        ),
        encoding="utf-8",
    )

    # 已校验配置。
    settings = AppSettings.load(env_file)

    assert settings.llm.model == "test-model"
    assert settings.llm.timeout_seconds == 120
    assert settings.llm.thinking_mode == "disabled"
    assert settings.tencentcloud is None
    assert settings.asr_provider == "faster_whisper"
    assert settings.temp_storage.provider == "local"
    assert settings.temp_storage.delete_after_process is True


# 进程环境变量应覆盖 .env，便于容器安全注入。
def test_process_environment_overrides_env_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证配置优先级。"""

    for key in CONFIG_KEYS:
        monkeypatch.delenv(key, raising=False)
    # 基础环境文件。
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            (
                "KW_FEISHU_APP_ID=cli_test",
                "KW_FEISHU_APP_SECRET=feishu-secret",
                "KW_LLM_API_KEY=llm-secret",
                "KW_LLM_BASE_URL=https://llm.example/v1",
                "KW_LLM_MODEL=file-model",
                "KW_DATABASE_URL=postgresql+psycopg://localhost/knowwhere",
            )
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("KW_LLM_MODEL", "environment-model")

    # 已覆盖配置。
    settings = AppSettings.load(env_file)

    assert settings.llm.model == "environment-model"


# 视觉模型使用独立变量，并规范控制台显示名称和根地址。
def test_env_file_loads_independent_vision_model(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证视觉模型配置隔离。"""

    for key in CONFIG_KEYS:
        monkeypatch.delenv(key, raising=False)
    # 包含文本与视觉两套模型的环境文件。
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            (
                "KW_FEISHU_APP_ID=cli_test",
                "KW_FEISHU_APP_SECRET=feishu-secret",
                "KW_LLM_API_KEY=llm-secret",
                "KW_LLM_BASE_URL=https://llm.example/v1",
                "KW_LLM_MODEL=text-model",
                "KW_VISION_API_KEY=vision-secret",
                "KW_VISION_BASE_URL=https://open.bigmodel.cn/api/paas/v4/",
                "KW_VISION_MODEL=GLM-4.6V",
                "KW_DATABASE_URL=postgresql+psycopg://localhost/knowwhere",
            )
        ),
        encoding="utf-8",
    )

    # 已校验配置。
    settings = AppSettings.load(env_file)

    assert settings.vision is not None
    assert settings.vision.model == "glm-4.6v"
    assert settings.vision.base_url == "https://open.bigmodel.cn/api/paas/v4"


# B站使用独立请求与音频资源限制，并复用全局 FFmpeg 路径。
def test_env_file_loads_bilibili_limits(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证B站媒体配置从扁平环境变量加载。"""

    for key in CONFIG_KEYS:
        monkeypatch.delenv(key, raising=False)
    # 包含B站限制的最小环境文件。
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            (
                "KW_FEISHU_APP_ID=cli_test",
                "KW_FEISHU_APP_SECRET=feishu-secret",
                "KW_LLM_API_KEY=llm-secret",
                "KW_LLM_BASE_URL=https://llm.example/v1",
                "KW_LLM_MODEL=text-model",
                "KW_BILIBILI_REQUEST_TIMEOUT_SECONDS=90",
                "KW_BILIBILI_MAX_AUDIO_BYTES=12345678",
                "KW_FFMPEG_PATH=C:/tools/ffmpeg.exe",
                "KW_DATABASE_URL=postgresql+psycopg://localhost/knowwhere",
            )
        ),
        encoding="utf-8",
    )

    # 已校验配置。
    settings = AppSettings.load(env_file)

    assert settings.bilibili.request_timeout_seconds == 90
    assert settings.bilibili.max_audio_bytes == 12_345_678
    assert settings.bilibili.ffmpeg_path == "C:/tools/ffmpeg.exe"


# 小红书使用独立请求和媒体限制，并复用全局 FFmpeg 路径。
def test_env_file_loads_xiaohongshu_limits(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证小红书媒体配置从扁平环境变量加载。"""

    for key in CONFIG_KEYS:
        monkeypatch.delenv(key, raising=False)
    # 包含小红书限制的最小环境文件。
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            (
                "KW_FEISHU_APP_ID=cli_test",
                "KW_FEISHU_APP_SECRET=feishu-secret",
                "KW_LLM_API_KEY=llm-secret",
                "KW_LLM_BASE_URL=https://llm.example/v1",
                "KW_LLM_MODEL=text-model",
                "KW_XIAOHONGSHU_REQUEST_TIMEOUT_SECONDS=95",
                "KW_XIAOHONGSHU_COOKIE=a1=test-session; web_session=test-secret",
                "KW_XIAOHONGSHU_MAX_IMAGE_BYTES=2345678",
                "KW_XIAOHONGSHU_MAX_VIDEO_BYTES=3456789",
                "KW_XIAOHONGSHU_MAX_IMAGES=20",
                "KW_FFMPEG_PATH=C:/tools/ffmpeg.exe",
                "KW_DATABASE_URL=postgresql+psycopg://localhost/knowwhere",
            )
        ),
        encoding="utf-8",
    )

    # 已校验配置。
    settings = AppSettings.load(env_file)

    assert settings.xiaohongshu.request_timeout_seconds == 95
    assert settings.xiaohongshu.max_image_bytes == 2_345_678
    assert settings.xiaohongshu.max_video_bytes == 3_456_789
    assert settings.xiaohongshu.max_images == 20
    assert settings.xiaohongshu.ffmpeg_path == "C:/tools/ffmpeg.exe"
    assert settings.xiaohongshu.cookie is not None
    assert settings.xiaohongshu.cookie.get_secret_value() == (
        "a1=test-session; web_session=test-secret"
    )
    assert "test-secret" not in repr(settings.xiaohongshu)
    assert "test-secret" not in settings.xiaohongshu.model_dump_json()

    monkeypatch.setenv("KW_XIAOHONGSHU_COOKIE", "a1=environment-session")
    assert AppSettings.load(env_file).xiaohongshu.cookie.get_secret_value() == (
        "a1=environment-session"
    )
    monkeypatch.setenv("KW_XIAOHONGSHU_COOKIE", "")
    assert AppSettings.load(env_file).xiaohongshu.cookie is None
    monkeypatch.setenv("KW_XIAOHONGSHU_COOKIE", "a1=private-cookie\nInjected: yes")
    with pytest.raises(ValidationError, match="单行 ASCII") as caught:
        AppSettings.load(env_file)
    assert "private-cookie" not in str(caught.value)


# 未配置会话或只包含空格时必须保持匿名模式。
@pytest.mark.parametrize("cookie", [None, "", "   "])
def test_xiaohongshu_empty_cookie_is_anonymous(cookie: str | None) -> None:
    """验证 Cookie 的默认和空白行为。"""

    assert XiaohongshuSettings.model_validate({"cookie": cookie}).cookie is None
    assert XiaohongshuSettings().cookie is None


# 换行和非 ASCII 输入不得进入请求头，也不得通过校验异常暴露凭据。
@pytest.mark.parametrize("suffix", ["\r\nInjected: yes", "\t", "中文"])
def test_xiaohongshu_invalid_cookie_is_redacted(suffix: str) -> None:
    """验证无效会话的安全提示。"""

    with pytest.raises(ValidationError, match="单行 ASCII") as caught:
        XiaohongshuSettings.model_validate({"cookie": "a1=private-cookie" + suffix})
    assert "private-cookie" not in str(caught.value)


# 无效 LLM 地址必须在启动配置阶段失败，而不是等到首次付费请求。
def test_invalid_llm_base_url_is_rejected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 LLM 根地址格式。"""

    for key in CONFIG_KEYS:
        monkeypatch.delenv(key, raising=False)
    # 包含无效地址的环境文件。
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            (
                "KW_FEISHU_APP_ID=cli_test",
                "KW_FEISHU_APP_SECRET=feishu-secret",
                "KW_LLM_API_KEY=llm-secret",
                "KW_LLM_BASE_URL=missing-scheme.example/v1",
                "KW_LLM_MODEL=test-model",
                "KW_DATABASE_URL=postgresql+psycopg://localhost/knowwhere",
            )
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValidationError, match="KW_LLM_BASE_URL"):
        AppSettings.load(env_file)


# 数据库连接包含凭据，缺少环境配置时必须失败而不能回退到代码默认值。
def test_database_url_is_required(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """验证数据库地址没有硬编码回退值。"""

    for key in CONFIG_KEYS:
        monkeypatch.delenv(key, raising=False)
    # 不包含数据库地址的最小环境文件。
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            (
                "KW_FEISHU_APP_ID=cli_test",
                "KW_FEISHU_APP_SECRET=feishu-secret",
                "KW_LLM_API_KEY=llm-secret",
                "KW_LLM_BASE_URL=https://llm.example/v1",
                "KW_LLM_MODEL=test-model",
            )
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="KW_DATABASE_URL"):
        AppSettings.load(env_file)


# 用户可以选择本地 ASR、本地目录并保留临时文件用于调试。
def test_env_file_loads_local_asr_and_temp_lifecycle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证本地媒体配置。"""

    for key in CONFIG_KEYS:
        monkeypatch.delenv(key, raising=False)
    # 用户指定的临时目录。
    temp_root = tmp_path / "media-temp"
    # 本地 ASR 环境文件。
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            (
                "KW_FEISHU_APP_ID=cli_test",
                "KW_FEISHU_APP_SECRET=feishu-secret",
                "KW_LLM_API_KEY=llm-secret",
                "KW_LLM_BASE_URL=https://llm.example/v1",
                "KW_LLM_MODEL=test-model",
                "KW_DATABASE_URL=postgresql+psycopg://localhost/knowwhere",
                "KW_ASR_PROVIDER=faster_whisper",
                "KW_TEMP_STORAGE_PROVIDER=local",
                f"KW_TEMP_LOCAL_ROOT={temp_root}",
                "KW_TEMP_DELETE_AFTER_PROCESS=false",
                "KW_FASTER_WHISPER_MODEL=medium",
                "KW_FASTER_WHISPER_DEVICE=cpu",
                "KW_FASTER_WHISPER_COMPUTE_TYPE=int8",
                "KW_FASTER_WHISPER_LANGUAGE=",
            )
        ),
        encoding="utf-8",
    )

    # 已校验的本地媒体配置。
    settings = AppSettings.load(env_file)

    assert settings.asr_provider == "faster_whisper"
    assert settings.temp_storage.provider == "local"
    assert settings.temp_storage.local_root == temp_root
    assert settings.temp_storage.delete_after_process is False
    assert settings.faster_whisper.model == "medium"
    assert settings.faster_whisper.device == "cpu"
    assert settings.faster_whisper.compute_type == "int8"
    assert settings.faster_whisper.language is None


# 腾讯 ASR 不允许使用本地临时产物冒充 COS URL。
def test_tencent_asr_rejects_local_temp_storage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证腾讯 ASR 与 COS 的强制组合。"""

    for key in CONFIG_KEYS:
        monkeypatch.delenv(key, raising=False)
    # 包含完整腾讯凭据但错误选择本地存储的环境文件。
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            (
                "KW_FEISHU_APP_ID=cli_test",
                "KW_FEISHU_APP_SECRET=feishu-secret",
                "KW_LLM_API_KEY=llm-secret",
                "KW_LLM_BASE_URL=https://llm.example/v1",
                "KW_LLM_MODEL=test-model",
                "KW_DATABASE_URL=postgresql+psycopg://localhost/knowwhere",
                "KW_ASR_PROVIDER=tencent",
                "KW_TEMP_STORAGE_PROVIDER=local",
                "KW_TENCENTCLOUD_APP_ID=1234567890",
                "KW_TENCENTCLOUD_SECRET_ID=test-id",
                "KW_TENCENTCLOUD_SECRET_KEY=test-key",
                "KW_COS_REGION=ap-shanghai",
                "KW_COS_BUCKET=test-1234567890",
            )
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValidationError, match="只能搭配.*tencent_cos"):
        AppSettings.load(env_file)



def test_tesseract_does_not_require_vision_credentials(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key in CONFIG_KEYS:
        monkeypatch.delenv(key, raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            (
                "KW_FEISHU_APP_ID=cli_test",
                "KW_FEISHU_APP_SECRET=feishu-secret",
                "KW_LLM_API_KEY=llm-secret",
                "KW_LLM_BASE_URL=https://llm.example/v1",
                "KW_LLM_MODEL=test-model",
                "KW_DATABASE_URL=postgresql+psycopg://localhost/knowwhere",
                "KW_VISION_PROVIDER=tesseract",
                "KW_VISION_API_KEY=leftover",
                "KW_TESSERACT_LANGUAGES=chi_sim+eng",
                "KW_TESSERACT_TIMEOUT_SECONDS=10",
            )
        ),
        encoding="utf-8",
    )

    settings = AppSettings.load(env_file)

    assert settings.vision_provider == "tesseract"
    assert settings.vision is None
    assert settings.tesseract.languages == "chi_sim+eng"
    assert settings.tesseract.timeout_seconds == 10
