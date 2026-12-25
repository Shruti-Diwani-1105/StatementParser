"""Tesseract OCR engine with coordinate mapping, line reconstruction, and confidence scoring."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import List, Optional, Tuple

import fitz
import numpy as np
import pytesseract
from PIL import Image
from pytesseract import Output

from backend.image_preprocessor import ImagePreprocessor
from backend.models import TextLine, TextWord


def resolve_tesseract_executable(custom_path: Optional[str] = None) -> Optional[str]:
    """Locate the Tesseract OCR binary across macOS, Windows, and bundled PyInstaller apps."""
    candidates: List[str] = []
    if custom_path:
        candidates.append(custom_path)

    env_cmd = os.environ.get("TESSERACT_CMD")
    if env_cmd:
        candidates.append(env_cmd)

    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        meipass = Path(sys._MEIPASS)  # type: ignore[attr-defined]
        candidates.extend(
            [
                str(meipass / "tesseract" / "tesseract.exe"),
                str(meipass / "tesseract" / "tesseract"),
                str(meipass / "tesseract"),
            ]
        )

    found = shutil.which("tesseract")
    if found:
        candidates.append(found)

    if sys.platform == "darwin":
        candidates.extend(
            [
                "/opt/homebrew/bin/tesseract",
                "/usr/local/bin/tesseract",
                "/opt/local/bin/tesseract",
            ]
        )
    elif os.name == "nt":
        candidates.extend(
            [
                r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            ]
        )
    else:
        candidates.extend(["/usr/bin/tesseract", "/usr/local/bin/tesseract"])

    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    return None


def cluster_words_into_lines(words: List[TextWord], y_tolerance: float = 4.5) -> List[TextLine]:
    """
    Group positioned TextWords into horizontal TextLines sorted top-to-bottom, left-to-right.
    """
    if not words:
        return []

    sorted_words = sorted(words, key=lambda w: (w.center_y, w.x0))
    clusters: List[List[TextWord]] = []

    for word in sorted_words:
        placed = False
        w_h = max(1.0, word.y1 - word.y0)
        min_overlap_req = 0.40 if word.source == "digital" else 0.10
        for cluster in reversed(clusters[-8:]):
            anchor = cluster[0]
            avg_y = sum(w.center_y for w in cluster) / len(cluster)
            if abs(word.center_y - avg_y) <= y_tolerance and abs(word.center_y - anchor.center_y) <= (y_tolerance * 1.25):
                # Also verify vertical band overlap so tightly spaced stacked lines never merge
                c_y0 = min(w.y0 for w in cluster)
                c_y1 = max(w.y1 for w in cluster)
                c_h = max(1.0, c_y1 - c_y0)
                overlap = min(word.y1, c_y1) - max(word.y0, c_y0)
                if overlap >= min(w_h, c_h) * min_overlap_req:
                    cluster.append(word)
                    placed = True
                    break
        if not placed:
            clusters.append([word])

    lines: List[TextLine] = []
    for cluster in clusters:
        cluster.sort(key=lambda w: w.x0)
        line_text = " ".join(w.text for w in cluster)
        confs = [w.confidence for w in cluster if w.confidence >= 0]
        avg_conf = sum(confs) / len(confs) if confs else 100.0
        lines.append(
            TextLine(
                text=line_text,
                words=cluster,
                y0=min(w.y0 for w in cluster),
                y1=max(w.y1 for w in cluster),
                page_num=cluster[0].page_num,
                confidence=round(avg_conf, 2),
                source=cluster[0].source,
            )
        )

    lines.sort(key=lambda ln: ln.y0)
    return lines


class OCREngine:
    """Runs preprocessed Tesseract OCR on PDF pages or images and returns scaled TextWords."""

    def __init__(
        self,
        dpi: int = 300,
        language: str = "eng",
        psm: int = 6,
        tesseract_cmd: Optional[str] = None,
        enable_deskew: bool = True,
        enable_denoise: bool = True,
        enable_contrast_enhance: bool = True,
    ) -> None:
        self.dpi = max(150, min(600, int(dpi)))
        self.language = language or "eng"
        self.psm = int(psm)
        self.tesseract_cmd = resolve_tesseract_executable(tesseract_cmd)
        if self.tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = self.tesseract_cmd

        self.preprocessor = ImagePreprocessor(
            enable_deskew=enable_deskew,
            enable_denoise=enable_denoise,
            enable_contrast_enhance=enable_contrast_enhance,
        )

    def is_available(self) -> Tuple[bool, str]:
        """Verify Tesseract executable is accessible."""
        cmd = self.tesseract_cmd or resolve_tesseract_executable()
        if not cmd:
            return False, "Tesseract OCR binary not found on this system."
        try:
            pytesseract.pytesseract.tesseract_cmd = cmd
            version = pytesseract.get_tesseract_version()
            return True, f"Tesseract {version} ({cmd})"
        except Exception as exc:
            return False, f"Tesseract error: {exc}"

    def ocr_pdf_page(
        self, page: fitz.Page, page_num: int
    ) -> Tuple[str, List[TextWord], List[TextLine], float]:
        """
        Render a PyMuPDF page at high DPI, preprocess with OpenCV, run Tesseract OCR,
        and map bounding boxes back into PDF point coordinates (72 DPI).
        Automatically retries with an alternate PSM / grayscale CLAHE pass if the primary
        OCR yield is sparse or low-confidence.
        """
        zoom = self.dpi / 72.0
        # Ensure dense photographed/scanned pages render wide enough for crisp OCR glyphs
        if page.rect.width * zoom < 2100.0:
            zoom = max(zoom, 2100.0 / max(1.0, page.rect.width))
        matrix = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=matrix, alpha=False)
        pil_img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)

        processed_img = self.preprocessor.preprocess(pil_img)
        raw_text, words, lines, avg_conf = self.ocr_image(
            processed_img, page_num=page_num, coord_scale=1.0 / zoom, psm_override=self.psm
        )

        # Fallback retry on sparse/noisy scans (e.g. faint print or borderlines) using psm=4 on CLAHE grayscale
        if len(lines) < 2 or avg_conf < 45.0:
            import cv2

            gray = self.preprocessor._to_grayscale(pil_img)
            clahe_img = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8)).apply(gray)
            if self.preprocessor.enable_deskew:
                clahe_img, _ = self.preprocessor.deskew(clahe_img)
            retry_text, retry_words, retry_lines, retry_conf = self.ocr_image(
                clahe_img, page_num=page_num, coord_scale=1.0 / zoom, psm_override=4
            )
            if (len(retry_words) > len(words) and retry_conf >= avg_conf - 5.0) or (
                len(lines) < 2 and len(retry_lines) >= 2
            ):
                return retry_text, retry_words, retry_lines, retry_conf

        return raw_text, words, lines, avg_conf

    def ocr_image(
        self,
        image: Image.Image | np.ndarray,
        page_num: int = 1,
        coord_scale: float = 1.0,
        psm_override: Optional[int] = None,
    ) -> Tuple[str, List[TextWord], List[TextLine], float]:
        """Run Tesseract image_to_data and build structured TextWords, TextLines, and confidence."""
        available, err = self.is_available()
        if not available:
            raise RuntimeError(err)

        psm = int(psm_override if psm_override is not None else self.psm)
        config = f"--oem 3 --psm {psm} -c preserve_interword_spaces=1"
        data = pytesseract.image_to_data(
            image,
            lang=self.language,
            config=config,
            output_type=Output.DICT,
        )

        words: List[TextWord] = []
        n_boxes = len(data.get("text", []))
        confidences: List[float] = []

        for i in range(n_boxes):
            raw_txt = (data["text"][i] or "").strip()
            if not raw_txt:
                continue
            try:
                conf = float(data["conf"][i])
            except (ValueError, TypeError):
                conf = -1.0

            left = float(data["left"][i]) * coord_scale
            top = float(data["top"][i]) * coord_scale
            width = float(data["width"][i]) * coord_scale
            height = float(data["height"][i]) * coord_scale

            if conf >= 0:
                confidences.append(conf)

            words.append(
                TextWord(
                    text=raw_txt,
                    x0=round(left, 2),
                    y0=round(top, 2),
                    x1=round(left + width, 2),
                    y1=round(top + height, 2),
                    page_num=page_num,
                    confidence=round(max(0.0, conf), 2) if conf >= 0 else 60.0,
                    source="ocr",
                )
            )

        lines = cluster_words_into_lines(words, y_tolerance=6.5)
        raw_text = "\n".join(line.text for line in lines)
        avg_conf = round(sum(confidences) / len(confidences), 2) if confidences else 0.0
        return raw_text, words, lines, avg_conf
