"""本地 OCR 回归测试。"""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import call, patch

import pytest

from knowwhere.adapters.tesseract_ocr import TesseractOcrProvider
from knowwhere.application.ports import VisionInput
from knowwhere.config import TesseractSettings


def test_ocr_preserves_caption_and_image_order(tmp_path: Path) -> None:
    paths = (tmp_path / "one.jpg", tmp_path / "two.png")
    for path in paths:
        path.write_bytes(b"image")
    images = tuple(VisionInput(path=path, media_type="image/test") for path in paths)
    provider = TesseractOcrProvider(TesseractSettings(executable="ocr", timeout_seconds=10))

    with patch("knowwhere.adapters.tesseract_ocr.subprocess.run") as run:
        run.side_effect = [
            subprocess.CompletedProcess([], 0, stdout="  第一段 \n"),
            subprocess.CompletedProcess([], 0, stdout="Second page"),
        ]

        body = provider.describe(images, " 原配文 ")

    assert body == "作品配文：原配文\n\n第 1 张图片：\n第一段\n\n第 2 张图片：\nSecond page"
    assert [c.args for c in run.call_args_list] == [
        call(["ocr", str(path.resolve()), "stdout", "-l", "chi_sim+eng"]).args for path in paths
    ]
    assert all(c.kwargs["timeout"] == 10 for c in run.call_args_list)


def test_missing_tesseract_has_an_actionable_error(tmp_path: Path) -> None:
    path = tmp_path / "image.png"
    path.write_bytes(b"image")
    provider = TesseractOcrProvider(TesseractSettings())

    with (
        patch("knowwhere.adapters.tesseract_ocr.subprocess.run", side_effect=FileNotFoundError),
        pytest.raises(RuntimeError, match="KW_TESSERACT_PATH"),
    ):
        provider.describe((VisionInput(path, "image/png"),), "")
