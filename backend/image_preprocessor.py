"""OpenCV image preprocessing pipeline for scanned PDF pages prior to Tesseract OCR."""

from __future__ import annotations

from typing import Tuple

import cv2
import numpy as np
from PIL import Image


class ImagePreprocessor:
    """Applies deskewing, denoising, contrast enhancement, and thresholding for crisp OCR."""

    def __init__(
        self,
        enable_deskew: bool = True,
        enable_denoise: bool = True,
        enable_contrast_enhance: bool = True,
    ) -> None:
        self.enable_deskew = enable_deskew
        self.enable_denoise = enable_denoise
        self.enable_contrast_enhance = enable_contrast_enhance

    def preprocess(self, image: Image.Image | np.ndarray) -> np.ndarray:
        """
        Process a PIL Image or numpy BGR/RGB array and return an OCR-ready grayscale/binary numpy array.
        Handles uneven lighting, paper creases/shadows, small phone photos, and skew.
        """
        img = self._to_grayscale(image)

        # Upscale low-resolution scans/photos so small table fonts have sufficient pixel height for OCR
        h, w = img.shape[:2]
        if w < 1800:
            scale = min(2.5, 2200.0 / max(1, w))
            img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)

        # Normalize uneven lighting / shadows / creases from photographed paper
        img = self._normalize_illumination(img)

        if self.enable_denoise:
            # Mild denoise preserves sharp text edges and decimal points
            img = cv2.fastNlMeansDenoising(img, h=7, templateWindowSize=7, searchWindowSize=21)

        if self.enable_contrast_enhance:
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            img = clahe.apply(img)

        if self.enable_deskew:
            img, _angle = self.deskew(img)

        img = self._binarize(img)
        return img

    @staticmethod
    def _normalize_illumination(gray: np.ndarray) -> np.ndarray:
        """Flatten shadows, paper creases, and dark edges by dividing by estimated background."""
        h, w = gray.shape[:2]
        quad_means = [
            float(np.mean(gray[: h // 2, : w // 2])),
            float(np.mean(gray[: h // 2, w // 2 :])),
            float(np.mean(gray[h // 2 :, : w // 2])),
            float(np.mean(gray[h // 2 :, w // 2 :])),
        ]
        # Skip heavy background division on already clean white-background scans
        if min(quad_means) > 225.0 and (max(quad_means) - min(quad_means)) < 15.0:
            return gray
        kernel = np.ones((7, 7), np.uint8)
        dilated = cv2.dilate(gray, kernel)
        bg = cv2.medianBlur(dilated, 31)
        return cv2.divide(gray, bg, scale=255)

    @staticmethod
    def _to_grayscale(image: Image.Image | np.ndarray) -> np.ndarray:
        if isinstance(image, Image.Image):
            arr = np.array(image.convert("RGB"))
            return cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
        arr = np.asarray(image)
        if arr.ndim == 3:
            if arr.shape[2] == 4:
                return cv2.cvtColor(arr, cv2.COLOR_RGBA2GRAY)
            return cv2.cvtColor(arr, cv2.COLOR_BGR2GRAY)
        return arr

    @staticmethod
    def _binarize(gray: np.ndarray) -> np.ndarray:
        """
        Combine gentle unsharp masking + Otsu binarization, falling back to adaptive
        thresholding when page illumination varies significantly across quadrants.
        """
        # Check illumination variance across 4 quadrants
        h, w = gray.shape
        quad_means = [
            float(np.mean(gray[: h // 2, : w // 2])),
            float(np.mean(gray[: h // 2, w // 2 :])),
            float(np.mean(gray[h // 2 :, : w // 2])),
            float(np.mean(gray[h // 2 :, w // 2 :])),
        ]
        uneven_lighting = (max(quad_means) - min(quad_means)) > 25.0

        if uneven_lighting:
            binary = cv2.adaptiveThreshold(
                gray,
                255,
                cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                cv2.THRESH_BINARY,
                31,
                11,
            )
        else:
            _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

        return binary

    @staticmethod
    def deskew(gray: np.ndarray, max_angle: float = 12.0) -> Tuple[np.ndarray, float]:
        """
        Estimate text line skew angle using Hough lines / minAreaRect on inverted binary pixels
        and rotate to align horizontally. Ignores negligible skew (< 0.25 degrees).
        """
        # Invert so text strokes are white foreground
        _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

        # Dilate horizontally to connect characters into text lines
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (25, 3))
        dilated = cv2.dilate(thresh, kernel, iterations=1)

        # Use probabilistic Hough lines for robust skew estimation on tables/text
        lines = cv2.HoughLinesP(
            dilated,
            rho=1,
            theta=np.pi / 180.0,
            threshold=100,
            minLineLength=max(40, gray.shape[1] // 10),
            maxLineGap=20,
        )

        angles = []
        if lines is not None:
            for line in lines:
                coords = np.asarray(line).reshape(-1)
                if coords.size < 4:
                    continue
                x1, y1, x2, y2 = int(coords[0]), int(coords[1]), int(coords[2]), int(coords[3])
                dx = x2 - x1
                dy = y2 - y1
                if abs(dx) < 10:
                    continue
                angle = float(np.degrees(np.arctan2(dy, dx)))
                if abs(angle) <= max_angle:
                    angles.append(angle)

        if not angles:
            return gray, 0.0

        median_angle = float(np.median(angles))
        if abs(median_angle) < 0.25:
            return gray, 0.0

        h, w = gray.shape[:2]
        center = (w / 2.0, h / 2.0)
        rot_mat = cv2.getRotationMatrix2D(center, median_angle, 1.0)
        rotated = cv2.warpAffine(
            gray,
            rot_mat,
            (w, h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_REPLICATE,
        )
        return rotated, round(median_angle, 3)
