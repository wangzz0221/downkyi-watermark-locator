import argparse
import sys
from pathlib import Path

import cv2
import numpy as np


Rect = tuple[int, int, int, int]


def _load_image(path: Path) -> np.ndarray:
    img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if img is None:
        raise FileNotFoundError(f"无法读取图片: {path}")
    return img


def _split_image_and_mask(img: np.ndarray) -> tuple[np.ndarray, np.ndarray | None]:
    if img.ndim == 2:
        return img, None

    if img.shape[2] == 4:
        bgr = img[:, :, :3]
        alpha = img[:, :, 3]
        mask = cv2.threshold(alpha, 0, 255, cv2.THRESH_BINARY)[1]
        return bgr, mask

    return img[:, :, :3], None


def locate_watermark(photo_path: Path, watermark_path: Path) -> tuple[int, int, int, int, float]:
    photo_raw = _load_image(photo_path)
    watermark_raw = _load_image(watermark_path)

    photo, _ = _split_image_and_mask(photo_raw)
    watermark, mask = _split_image_and_mask(watermark_raw)

    if photo.ndim == 3:
        photo = cv2.cvtColor(photo, cv2.COLOR_BGR2GRAY)
    if watermark.ndim == 3:
        watermark = cv2.cvtColor(watermark, cv2.COLOR_BGR2GRAY)

    ph, pw = photo.shape[:2]
    h, w = watermark.shape[:2]
    if h > ph or w > pw:
        raise ValueError("水印模板尺寸不能大于原图尺寸")

    result = cv2.matchTemplate(photo, watermark, cv2.TM_CCOEFF_NORMED, mask=mask)
    _, max_val, _, max_loc = cv2.minMaxLoc(result)

    x, y = max_loc
    return w, h, x, y, float(max_val)


def auto_locate_corner_watermark(photo_path: Path) -> tuple[int, int, int, int, float]:
    """自动检测左上角水印（台标/角标场景）。"""
    img = _load_image(photo_path)
    if img.ndim == 2:
        gray = img
    else:
        gray = cv2.cvtColor(img[:, :, :3], cv2.COLOR_BGR2GRAY)

    h, w = gray.shape[:2]
    roi_w = max(1, int(w * 0.4))
    roi_h = max(1, int(h * 0.3))
    roi = gray[:roi_h, :roi_w]

    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (11, 11))
    tophat = cv2.morphologyEx(roi, cv2.MORPH_TOPHAT, kernel)
    tophat = cv2.GaussianBlur(tophat, (3, 3), 0)
    _, binary = cv2.threshold(tophat, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    binary = cv2.morphologyEx(
        binary,
        cv2.MORPH_CLOSE,
        cv2.getStructuringElement(cv2.MORPH_RECT, (7, 3)),
        iterations=2,
    )
    binary = cv2.dilate(binary, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)), iterations=1)

    num_labels, _, stats, _ = cv2.connectedComponentsWithStats(binary, connectivity=8)
    candidates: list[tuple[float, int, int, int, int]] = []

    for i in range(1, num_labels):
        x, y, cw, ch, area = stats[i]
        if area < 40:
            continue
        if cw < 12 or ch < 8:
            continue
        if cw > roi_w * 0.7 or ch > roi_h * 0.7:
            continue

        center_penalty = (x / max(roi_w, 1)) + (y / max(roi_h, 1))
        area_score = min(area / 1200.0, 1.0)
        score = area_score - 0.35 * center_penalty
        candidates.append((score, x, y, cw, ch))

    if not candidates:
        raise RuntimeError("未检测到明显左上角水印区域，可尝试模板匹配模式")

    candidates.sort(key=lambda t: t[0], reverse=True)
    best_score, x, y, bw, bh = candidates[0]

    pad = 3
    x0 = max(0, x - pad)
    y0 = max(0, y - pad)
    x1 = min(roi_w, x + bw + pad)
    y1 = min(roi_h, y + bh + pad)

    out_w = int(x1 - x0)
    out_h = int(y1 - y0)
    conf = float(max(0.0, min(1.0, best_score + 0.5)))
    return out_w, out_h, int(x0), int(y0), conf


def _rect_from_xywh(x: int, y: int, w: int, h: int) -> Rect:
    return int(x), int(y), int(w), int(h)


def _normalize_rect(x0: int, y0: int, x1: int, y1: int, max_w: int, max_h: int) -> Rect:
    left = max(0, min(x0, x1))
    top = max(0, min(y0, y1))
    right = min(max_w - 1, max(x0, x1))
    bottom = min(max_h - 1, max(y0, y1))

    w = max(1, right - left + 1)
    h = max(1, bottom - top + 1)
    return int(left), int(top), int(w), int(h)


def _rect_br(rect: Rect) -> tuple[int, int]:
    x, y, w, h = rect
    return x + w - 1, y + h - 1


def _scale_rect(rect: Rect, scale: float) -> Rect:
    x, y, w, h = rect
    sx = int(round(x * scale))
    sy = int(round(y * scale))
    sw = max(1, int(round(w * scale)))
    sh = max(1, int(round(h * scale)))
    return sx, sy, sw, sh


def _clamp_point(x: int, y: int, max_w: int, max_h: int) -> tuple[int, int]:
    return max(0, min(x, max_w - 1)), max(0, min(y, max_h - 1))


def _run_gui_editor(photo_path: Path, init_rect: Rect | None, init_score: float | None) -> Rect | None:
    img_raw = _load_image(photo_path)
    img, _ = _split_image_and_mask(img_raw)
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)

    h, w = img.shape[:2]
    max_disp_w = 1400
    max_disp_h = 900
    scale = min(max_disp_w / w, max_disp_h / h, 1.0)

    disp = img if scale == 1.0 else cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)

    state = {
        "rect": init_rect,
        "auto_rect": init_rect,
        "drawing": False,
        "start": (0, 0),
        "cursor": (0, 0),
        "score": init_score,
    }

    window = "Watermark Locator GUI"

    def to_orig(xd: int, yd: int) -> tuple[int, int]:
        ox = int(round(xd / scale)) if scale > 0 else xd
        oy = int(round(yd / scale)) if scale > 0 else yd
        return _clamp_point(ox, oy, w, h)

    def mouse_cb(event: int, xd: int, yd: int, flags: int, param: object) -> None:
        del flags, param
        ox, oy = to_orig(xd, yd)
        state["cursor"] = (ox, oy)

        if event == cv2.EVENT_LBUTTONDOWN:
            state["drawing"] = True
            state["start"] = (ox, oy)
            state["rect"] = _normalize_rect(ox, oy, ox, oy, w, h)
        elif event == cv2.EVENT_MOUSEMOVE and state["drawing"]:
            sx, sy = state["start"]
            state["rect"] = _normalize_rect(sx, sy, ox, oy, w, h)
        elif event == cv2.EVENT_LBUTTONUP and state["drawing"]:
            sx, sy = state["start"]
            state["rect"] = _normalize_rect(sx, sy, ox, oy, w, h)
            state["drawing"] = False
            state["score"] = None

    cv2.namedWindow(window, cv2.WINDOW_NORMAL)
    cv2.setMouseCallback(window, mouse_cb)

    while True:
        # 支持点击窗口右上角 X 直接退出
        try:
            if cv2.getWindowProperty(window, cv2.WND_PROP_VISIBLE) < 1:
                cv2.destroyWindow(window)
                return None
        except cv2.error:
            return None

        frame = disp.copy()
        rect = state["rect"]
        if rect is not None:
            dx, dy, dw, dh = _scale_rect(rect, scale)
            p1 = (dx, dy)
            p2 = (dx + dw - 1, dy + dh - 1)
            cv2.rectangle(frame, p1, p2, (0, 255, 255), 2)

        title_line = "Drag(LMB): draw box | Enter/Space: confirm | A: auto box | R: reset | Q/Esc: quit"
        cv2.putText(frame, title_line, (12, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (30, 220, 30), 2, cv2.LINE_AA)

        if rect is not None:
            x, y, rw, rh = rect
            score_text = "manual"
            if state["score"] is not None:
                score_text = f"auto conf:{state['score']:.4f}"
            info = f"W:{rw} H:{rh} X:{x} Y:{y} | {score_text}"
        else:
            cx, cy = state["cursor"]
            info = f"Cursor X:{cx} Y:{cy} | no box"

        cv2.putText(frame, info, (12, 52), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2, cv2.LINE_AA)

        cv2.imshow(window, frame)
        key = cv2.waitKey(20) & 0xFF

        if key in (13, 32):
            if state["rect"] is not None:
                cv2.destroyWindow(window)
                return state["rect"]
        elif key in (ord("q"), 27):
            cv2.destroyWindow(window)
            return None
        elif key == ord("r"):
            state["rect"] = None
            state["score"] = None
        elif key == ord("a"):
            state["rect"] = state["auto_rect"]
            state["score"] = init_score


def _initial_detection(photo: Path, watermark: Path | None) -> tuple[Rect | None, float | None]:
    try:
        if watermark is not None:
            rw, rh, rx, ry, score = locate_watermark(photo, watermark)
        else:
            rw, rh, rx, ry, score = auto_locate_corner_watermark(photo)
        return _rect_from_xywh(rx, ry, rw, rh), score
    except Exception:
        return None, None


def main() -> int:
    parser = argparse.ArgumentParser(description="照片水印像素级定位")
    parser.add_argument("photo", type=Path, help="原图路径")
    parser.add_argument(
        "--watermark",
        type=Path,
        default=None,
        help="水印模板图路径（提供则走模板匹配；不提供则自动检测左上角水印）",
    )
    parser.add_argument("--gui", action="store_true", help="打开可视化界面：自动框 + 手动修正 + 实时坐标")
    parser.add_argument(
        "--show-score",
        action="store_true",
        help="附带输出匹配分数（0~1，越接近1越相似）",
    )

    args = parser.parse_args()

    try:
        if args.gui:
            init_rect, init_score = _initial_detection(args.photo, args.watermark)
            result = _run_gui_editor(args.photo, init_rect, init_score)
            if result is None:
                print("已取消")
                return 1
            x, y, w, h = result
            output = f"宽:{w} 高:{h} X:{x} Y:{y}"
            print(output)
            return 0

        if args.watermark is not None:
            w, h, x, y, score = locate_watermark(args.photo, args.watermark)
        else:
            w, h, x, y, score = auto_locate_corner_watermark(args.photo)

    except cv2.error as exc:
        print(f"错误: OpenCV GUI 不可用或图像处理失败: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 1

    output = f"宽:{w} 高:{h} X:{x} Y:{y}"
    if args.show_score:
        output += f" 匹配分数:{score:.4f}"
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
