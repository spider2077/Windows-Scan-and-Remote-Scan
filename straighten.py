"""Straighten a scan that lies a little crooked on the glass.
angle(image) finds the tilt from the long straight lines (paper edges, table lines, frames); if there are
too few, from the rows of text. fix(image) turns the picture by that angle and fills the corners white.
Needs OpenCV and NumPy; AVAILABLE is False without them and the page then hides the option."""
from PIL import Image

try:
    import cv2
    import numpy as np
    AVAILABLE = True
except ImportError:                                   # the rest of ScanRemote works without it
    AVAILABLE = False

LIMIT = 20.0        # more than this is not "a little crooked": leave the picture alone
TOO_SMALL = 0.15    # degrees; not worth blurring the picture for


def _grey(image, side=1400):
    grey = np.array(image.convert("L"))
    scale = side / max(grey.shape)
    if scale < 1:
        grey = cv2.resize(grey, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return grey


def _from_lines(grey):
    height, width = grey.shape
    edges = cv2.Canny(grey, 50, 150)
    found = cv2.HoughLinesP(edges, 1, np.pi / 1440, threshold=80,
                            minLineLength=int(min(width, height) * 0.18), maxLineGap=int(width * 0.015))
    if found is None:
        return None
    tilts, weights = [], []
    for x1, y1, x2, y2 in np.asarray(found).reshape(-1, 4).astype(float):
        tilt = (np.degrees(np.arctan2(y2 - y1, x2 - x1)) + 45) % 90 - 45    # upright lines count like level ones
        if abs(tilt) <= LIMIT:
            tilts.append(tilt)
            weights.append(np.hypot(x2 - x1, y2 - y1))
    if len(tilts) < 4:
        return None
    order = np.argsort(tilts)
    tilts, weights = np.array(tilts)[order], np.array(weights)[order]
    middle = tilts[np.searchsorted(np.cumsum(weights), weights.sum() / 2)]
    close = np.abs(tilts - middle) <= 1.0                                   # average the lines that agree
    if weights[close].sum() < 0.4 * weights.sum():
        return None                                                         # the lines point every which way
    return float(np.average(tilts[close], weights=weights[close]))


def _from_text(grey):
    """Rows of text: at the right angle the dark pixels pile up in sharp rows."""
    small = cv2.resize(grey, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    ink = (small < min(200, small.mean() - 25)).astype(np.float32)
    if ink.mean() < 0.005 or ink.mean() > 0.5:
        return None
    height, width = ink.shape
    centre = (width / 2, height / 2)

    def sharpness(tilt):
        turned = cv2.warpAffine(ink, cv2.getRotationMatrix2D(centre, tilt, 1), (width, height))
        rows = turned.sum(axis=1)
        return float(((rows[1:] - rows[:-1]) ** 2).sum())

    best = max(np.arange(-LIMIT, LIMIT + 0.01, 0.5), key=sharpness)
    best = max(np.arange(best - 0.5, best + 0.51, 0.1), key=sharpness)
    if sharpness(best) < 1.3 * sharpness(best + 3) or sharpness(best) < 1.3 * sharpness(best - 3):
        return None                                                         # no clear winner: not text rows
    return float(best)                                                      # warpAffine and PIL turn the same way


def content_box(image, tilt=0.0, pad=0.008):
    """Where the paper (or whatever lies on the glass) is: {x, y, w, h} as parts of the picture, or None
    when nothing clear is found or it fills the glass anyway. Goes by edges and ink, not by brightness,
    because the paper and the scanner lid are both white. image is the glass as scanned; with tilt the
    box is given for the picture straightened by that angle (geometry.py does the same turn)."""
    if not AVAILABLE:
        return None
    grey = _grey(image, 1000)
    height, width = grey.shape
    edges = cv2.Canny(cv2.GaussianBlur(grey, (5, 5), 0), 30, 90)
    band = max(4, int(min(width, height) * 0.012))            # the rim of the glass always shows a shadow line
    edges[:band, :] = 0; edges[-band:, :] = 0; edges[:, :band] = 0; edges[:, -band:] = 0
    mask = cv2.dilate(edges, np.ones((7, 7), np.uint8))
    if tilt:                                                   # turn the findings, not the picture: no false edge at the corners
        mask = cv2.warpAffine(mask, cv2.getRotationMatrix2D((width / 2, height / 2), tilt, 1), (width, height),
                              flags=cv2.INTER_NEAREST)
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    keep = [s for s in stats[1:] if s[cv2.CC_STAT_AREA] > 0.0006 * width * height
            and max(s[cv2.CC_STAT_WIDTH], s[cv2.CC_STAT_HEIGHT]) > 0.03 * max(width, height)]   # not dust
    if not keep:
        return None
    left = min(s[cv2.CC_STAT_LEFT] for s in keep) / width - pad
    top = min(s[cv2.CC_STAT_TOP] for s in keep) / height - pad
    right = max(s[cv2.CC_STAT_LEFT] + s[cv2.CC_STAT_WIDTH] for s in keep) / width + pad
    bottom = max(s[cv2.CC_STAT_TOP] + s[cv2.CC_STAT_HEIGHT] for s in keep) / height + pad
    left, top, right, bottom = max(0.0, left), max(0.0, top), min(1.0, right), min(1.0, bottom)
    if right - left < 0.03 or bottom - top < 0.03 or (right - left > 0.96 and bottom - top > 0.96):
        return None
    return {"x": round(float(left), 4), "y": round(float(top), 4), "w": round(float(right - left), 4), "h": round(float(bottom - top), 4)}


def angle(image):
    """Degrees to turn the picture (counter-clockwise, as PIL's rotate does) so it is straight, or None."""
    if not AVAILABLE:
        return None
    grey = _grey(image)
    tilt = _from_lines(grey)
    if tilt is None:
        tilt = _from_text(grey)
    if tilt is None or abs(tilt) < TOO_SMALL or abs(tilt) > LIMIT:
        return None
    return tilt


def fix(image):
    """Returns (picture, degrees). degrees is 0 when nothing was changed."""
    tilt = angle(image)
    if tilt is None:
        return image, 0.0
    black_white = image.mode == "1"
    work = image.convert("L") if image.mode in ("1", "P") else image
    turned = work.rotate(tilt, resample=Image.BICUBIC, expand=False,
                         fillcolor=255 if work.mode == "L" else (255,) * len(work.getbands()))
    if black_white:
        turned = turned.point(lambda v: 255 if v > 127 else 0).convert("1")
    turned.info.update(image.info)
    return turned, round(tilt, 1)
