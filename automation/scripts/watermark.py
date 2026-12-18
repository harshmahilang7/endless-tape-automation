"""Watermark removal utility for Google Flow generated images and video clips.

Cleans the bottom-right Flow sparkle/logo region using OpenCV Telea inpainting
so 2K story scenes and Shorts look completely clean.
"""

from __future__ import annotations

from pathlib import Path
import cv2
import numpy as np


def clean_image_watermark(image_path: Path, out_path: Path | None = None) -> Path:
    """Inpaint the bottom-right corner sparkle region on a single image."""
    out_path = out_path or image_path
    img = cv2.imread(str(image_path))
    if img is None:
        raise FileNotFoundError(f"Could not read image: {image_path}")

    h, w = img.shape[:2]
    mask = np.zeros((h, w), dtype=np.uint8)

    # Bottom-right corner region where Flow places its subtle sparkle badge
    box_w = max(90, int(w * 0.11))
    box_h = max(50, int(h * 0.08))
    x1 = max(0, w - box_w - int(w * 0.015))
    y1 = max(0, h - box_h - int(h * 0.015))
    x2 = w - int(w * 0.005)
    y2 = h - int(h * 0.005)
    mask[y1:y2, x1:x2] = 255

    cleaned = cv2.inpaint(img, mask, inpaintRadius=5, flags=cv2.INPAINT_TELEA)
    cv2.imwrite(str(out_path), cleaned)
    return out_path


def clean_video_watermark(video_path: Path, out_path: Path) -> Path:
    """Remove bottom-right Flow watermark across all frames of a short clip."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise FileNotFoundError(f"Could not open video: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    mask = np.zeros((h, w), dtype=np.uint8)
    box_w = max(90, int(w * 0.11))
    box_h = max(50, int(h * 0.08))
    mask[
        max(0, h - box_h - int(h * 0.015)) : h - int(h * 0.005),
        max(0, w - box_w - int(w * 0.015)) : w - int(w * 0.005),
    ] = 255

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(out_path), fourcc, fps, (w, h))

    while True:
        ret, frame = cap.read()
        if not ret:
            break
        cleaned = cv2.inpaint(frame, mask, inpaintRadius=5, flags=cv2.INPAINT_TELEA)
        writer.write(cleaned)

    cap.release()
    writer.release()
    return out_path
