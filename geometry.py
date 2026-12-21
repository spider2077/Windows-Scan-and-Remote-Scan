"""Straighten + crop + rotate as one adjustment, so the saved scan is exactly what the preview showed.

The order is always: 1. turn the whole glass by `tilt` degrees around its middle (straighten),
2. cut out the crop box (given as parts 0-1 of that straightened picture), 3. rotate by quarter turns.

plan() says which part of the glass the scanner has to read for that; cut() makes the final picture
from what the scanner returned. Pillow only."""
import math

from PIL import Image

FULL = {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}


def _matrix(tilt):
    """Pillow's own rotate(tilt): a point d away from the turning point comes from M*d in the source."""
    phi = -math.radians(tilt)
    return lambda dx, dy: (math.cos(phi) * dx + math.sin(phi) * dy, -math.sin(phi) * dx + math.cos(phi) * dy)


def clean(crop):
    crop = crop or FULL
    x, y = (min(1.0, max(0.0, float(crop[k]))) for k in ("x", "y"))
    w, h = min(1.0 - x, max(0.0, float(crop["w"]))), min(1.0 - y, max(0.0, float(crop["h"])))
    if w < 0.02 or h < 0.02:
        raise ValueError("The selected area is too small.")
    return {"x": x, "y": y, "w": w, "h": h}


def plan(glass, crop, tilt, margin=6):
    """glass: (width, height) of the whole glass in pixels at the scan resolution.
    Returns the box of the glass to scan (left, top, right, bottom), the glass point that becomes the
    middle of the result, and the result's size."""
    width, height = glass
    crop = clean(crop)
    out_w, out_h = crop["w"] * width, crop["h"] * height
    cx, cy = (crop["x"] + crop["w"] / 2) * width, (crop["y"] + crop["h"] / 2) * height
    source = _matrix(tilt)
    dx, dy = source(cx - width / 2, cy - height / 2)
    middle = (width / 2 + dx, height / 2 + dy)
    corners = [source(sx * out_w / 2, sy * out_h / 2) for sx in (-1, 1) for sy in (-1, 1)]
    box = (max(0, math.floor(middle[0] + min(c[0] for c in corners)) - margin),
           max(0, math.floor(middle[1] + min(c[1] for c in corners)) - margin),
           min(width, math.ceil(middle[0] + max(c[0] for c in corners)) + margin),
           min(height, math.ceil(middle[1] + max(c[1] for c in corners)) + margin))
    if box[2] - box[0] < 16 or box[3] - box[1] < 16:
        raise ValueError("The selected area is outside the glass.")
    return {"box": box, "middle": middle, "size": (max(1, round(out_w)), max(1, round(out_h)))}


def cut(scanned, origin, plan_, tilt):
    """scanned: the picture of the planned box; origin: where its top-left really was on the glass."""
    black_white = scanned.mode == "1"
    work = scanned.convert("L") if scanned.mode in ("1", "P") else scanned
    white = 255 if work.mode == "L" else (255,) * len(work.getbands())
    centre = (plan_["middle"][0] - origin[0], plan_["middle"][1] - origin[1])
    out_w, out_h = plan_["size"]
    phi = -math.radians(tilt)                      # one exact resampling: result pixel -> scanned pixel
    a, b, d, e = math.cos(phi), math.sin(phi), -math.sin(phi), math.cos(phi)
    result = work.transform((out_w, out_h), Image.AFFINE,
                            (a, b, centre[0] - (a * out_w / 2 + b * out_h / 2),
                             d, e, centre[1] - (d * out_w / 2 + e * out_h / 2)),
                            resample=Image.BICUBIC if tilt else Image.NEAREST, fillcolor=white)   # beyond the glass: white
    if black_white:
        result = result.point(lambda v: 255 if v > 127 else 0).convert("1")
    return result


def quarters(image, quarter):
    """quarter: clockwise quarter turns, 0-3."""
    turn = {1: Image.ROTATE_270, 2: Image.ROTATE_180, 3: Image.ROTATE_90}.get(quarter % 4)
    return image.transpose(turn) if turn else image


def view(image, tilt, quarter):
    """The whole picture as the preview shows it: straightened, then rotated."""
    if tilt:
        work = image.convert("L") if image.mode in ("1", "P") else image
        image = work.rotate(tilt, resample=Image.BICUBIC,
                            fillcolor=255 if work.mode == "L" else (255,) * len(work.getbands()))
    return quarters(image, quarter)
