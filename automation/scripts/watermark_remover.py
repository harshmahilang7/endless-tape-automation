"""Exact Reverse Alpha-Blend Gemini Watermark Remover + 2px Rim Cleanup (from github.com/ishara-madu/gemini-watermark-remover).

Combines template-matched auto-localization in the bottom-right region with adaptive reverse alpha-blending
and a 2px anti-aliased rim inpaint pass for zero visible square/diamond residue on Flow PNGs & RGBA layers.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
BG_96 = ASSETS_DIR / "gemini_bg_96.png"
BG_48 = ASSETS_DIR / "gemini_bg_48.png"


def _detect_watermark_box(img_bgr: np.ndarray, mask_bgr: np.ndarray) -> tuple[int, int, int]:
    h, w = img_bgr.shape[:2]
    roi_x, roi_y = max(0, w - 320), max(0, h - 320)
    roi_gray = cv2.cvtColor(img_bgr[roi_y:, roi_x:], cv2.COLOR_BGR2GRAY).astype(np.float32)
    mask_gray = cv2.cvtColor(mask_bgr, cv2.COLOR_BGR2GRAY)

    best_score = -1.0
    best_box = (max(0, w - 100), max(0, h - 100), 48)
    for sz in range(32, 112, 2):
        if sz >= roi_gray.shape[0] or sz >= roi_gray.shape[1]:
            continue
        tpl = cv2.resize(mask_gray, (sz, sz), interpolation=cv2.INTER_AREA).astype(np.float32)
        res = cv2.matchTemplate(roi_gray, tpl, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(res)
        if max_val > best_score:
            best_score = max_val
            best_box = (roi_x + max_loc[0], roi_y + max_loc[1], sz)

    if best_score < 0.45:
        ratio = min(h, w) / 1536.0
        sz = max(16, int(round(96 * ratio)))
        margin = max(8, int(round(64 * ratio)))
        return max(0, w - margin - sz), max(0, h - margin - sz), sz
    return best_box


def remove_gemini_watermark_array(img_bgr: np.ndarray) -> np.ndarray:
    """Remove bottom-right Gemini sparkle watermark cleanly without over-darkening."""
    mask_src = BG_96 if BG_96.exists() else BG_48
    if not mask_src.exists():
        return img_bgr

    bg_img = cv2.imread(str(mask_src))
    if bg_img is None:
        return img_bgr

    wm_x, wm_y, size = _detect_watermark_box(img_bgr, bg_img)
    h, w = img_bgr.shape[:2]
    pad = 4
    px0, py0 = max(0, wm_x - pad), max(0, wm_y - pad)
    px1, py1 = min(w, wm_x + size + pad), min(h, wm_y + size + pad)
    patch = img_bgr[py0:py1, px0:px1].astype(np.float32)

    tpl_raw = cv2.resize(bg_img, (size, size), interpolation=cv2.INTER_LANCZOS4).max(axis=2).astype(np.float32) / 255.0
    tpl = np.pad(tpl_raw, ((wm_y - py0, py1 - (wm_y + size)), (wm_x - px0, px1 - (wm_x + size))))
    t_max = float(tpl.max())
    if t_max <= 0.05 or tpl.shape[:2] != patch.shape[:2]:
        return img_bgr

    outer = patch[tpl < t_max * 0.04].mean(axis=0)
    core = patch[tpl > t_max * 0.65].mean(axis=0)
    core_tpl = float(tpl[tpl > t_max * 0.65].mean())
    alpha_peak = float(np.clip(((core - outer) / np.maximum(255.0 - outer, 1.0)).mean(), 0.05, 0.95))
    gain = alpha_peak / max(core_tpl, 0.01)

    a = np.where(tpl < t_max * 0.02, 0.0, np.minimum(tpl * gain, 0.95))[:, :, None]
    cleaned = np.clip(np.round((patch - a * 255.0) / (1.0 - a)), 0, 255).astype(np.uint8)

    rim = ((tpl >= t_max * 0.015) & (tpl <= t_max * 0.35)).astype(np.uint8) * 255
    rim = cv2.dilate(rim, np.ones((3, 3), np.uint8), iterations=1)
    cleaned = cv2.inpaint(cleaned, rim, 3, cv2.INPAINT_TELEA)

    out = img_bgr.copy()
    out[py0:py1, px0:px1] = cleaned
    return out


def remove_gemini_watermark_file(path: Path, out_path: Path | None = None) -> Path:
    img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if img is None:
        raise FileNotFoundError(path)
    has_alpha = img.ndim == 3 and img.shape[2] == 4
    bgr = img[:, :, :3].copy()
    cleaned_bgr = remove_gemini_watermark_array(bgr)

    if has_alpha:
        alpha = img[:, :, 3].copy()
        mask_src = BG_96 if BG_96.exists() else BG_48
        if mask_src.exists():
            bg_img = cv2.imread(str(mask_src))
            if bg_img is not None:
                # Detect Gemini star watermark in BGR OR alpha channel of RGBA layer PNGs
                alpha_bgr = cv2.merge([alpha, alpha, alpha])
                wx_a, wy_a, sz_a = _detect_watermark_box(alpha_bgr, bg_img)
                wx_c, wy_c, sz_c = _detect_watermark_box(bgr, bg_img)
                # Prefer strong corner star match in alpha when layer background is transparent
                h, w = alpha.shape[:2]
                mask_gray = cv2.cvtColor(bg_img, cv2.COLOR_BGR2GRAY)
                tpl_a = cv2.resize(mask_gray, (sz_a, sz_a), interpolation=cv2.INTER_AREA).astype(np.float32)
                roi_a = alpha[wy_a:wy_a + sz_a, wx_a:wx_a + sz_a].astype(np.float32)
                score_a = cv2.minMaxLoc(cv2.matchTemplate(roi_a, tpl_a, cv2.TM_CCOEFF_NORMED))[1] if roi_a.shape == tpl_a.shape else 0.0

                wm_x, wm_y, size = (wx_a, wy_a, sz_a) if score_a >= 0.45 else (wx_c, wy_c, sz_c)
                px0, py0 = max(0, wm_x - 6), max(0, wm_y - 6)
                px1, py1 = min(w, wm_x + size + 6), min(h, wm_y + size + 6)
                sub_a = alpha[py0:py1, px0:px1]
                tpl_sub = np.pad(
                    cv2.resize(mask_gray, (size, size), interpolation=cv2.INTER_LANCZOS4).astype(np.float32) / 255.0,
                    ((wm_y - py0, py1 - (wm_y + size)), (wm_x - px0, px1 - (wm_x + size))),
                )
                if tpl_sub.shape == sub_a.shape:
                    outer_a = float(sub_a[tpl_sub < 0.05].mean()) if (tpl_sub < 0.05).any() else 255.0
                    star_mask = tpl_sub >= 0.06
                    if outer_a < 45.0:
                        # Isolated star over transparent background -> erase cleanly from alpha
                        sub_a[star_mask] = 0
                        alpha[py0:py1, px0:px1] = sub_a
                    else:
                        # Star over solid foreground rock/robe -> inpaint seamlessly
                        inpaint_m = cv2.dilate((tpl_sub >= 0.04).astype(np.uint8) * 255, np.ones((3, 3), np.uint8), iterations=1)
                        cleaned_bgr[py0:py1, px0:px1] = cv2.inpaint(cleaned_bgr[py0:py1, px0:px1], inpaint_m, 3, cv2.INPAINT_TELEA)
                        sub_a[star_mask] = int(min(255, round(outer_a)))
                        alpha[py0:py1, px0:px1] = sub_a

        b, g, r = cv2.split(cleaned_bgr)
        out = cv2.merge([b, g, r, alpha])
    else:
        out = cleaned_bgr

    target = out_path or path
    cv2.imwrite(str(target), out)
    return target
