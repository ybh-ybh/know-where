"""使用部署侧 Tesseract 提取已下载图片的文字。"""

from __future__ import annotations

import os
import subprocess

from knowwhere.application.ports import VisionInput, VisionProviderPort
from knowwhere.config import TesseractSettings


class TesseractOcrProvider(VisionProviderPort):
    """按原顺序提取图片文字，保留作品配文。"""

    def __init__(self, settings: TesseractSettings) -> None:
        self._settings = settings

    def describe(self, images: tuple[VisionInput, ...], caption: str) -> str:
        if not images:
            raise ValueError("图文作品至少需要一张图片")

        sections = [f"作品配文：{caption.strip()}"] if caption.strip() else []
        recognized_text = False
        for number, image in enumerate(images, start=1):
            text = self._recognize(image, number)
            sections.append(f"第 {number} 张图片：\n{text or '未识别到文字'}")
            recognized_text = recognized_text or bool(text)
        if not recognized_text and not caption.strip():
            raise ValueError("本地 OCR 未识别到文字，作品也没有配文")
        return "\n\n".join(sections)

    def _recognize(self, image: VisionInput, number: int) -> str:
        path = image.path.resolve()
        if not path.is_file() or path.stat().st_size == 0:
            raise ValueError(f"第 {number} 张 OCR 图片不存在或为空")
        try:
            result = subprocess.run(
                [self._settings.executable, str(path), "stdout", "-l", self._settings.languages],
                capture_output=True,
                check=True,
                encoding="utf-8",
                errors="replace",
                timeout=self._settings.timeout_seconds,
                env={**os.environ, "OMP_THREAD_LIMIT": "1"},
            )
        except FileNotFoundError as error:
            raise RuntimeError("本地 OCR 需要安装 Tesseract 并配置 KW_TESSERACT_PATH") from error
        except subprocess.TimeoutExpired as error:
            raise RuntimeError(f"第 {number} 张图片的本地 OCR 超时") from error
        except subprocess.CalledProcessError as error:
            raise RuntimeError(
                f"第 {number} 张图片 OCR 失败，请检查图片格式和 Tesseract 语言包"
            ) from error
        return result.stdout.strip()
