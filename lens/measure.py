"""Measures how much each frame of a clip changed, ignoring rain and camera moves."""
import cv2
import numpy as np

HEIGHT = 360


def remove_rain(img):
    # Rain is thin, bright and nearly vertical, so a sideways "opening" erases it
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 1))
    return cv2.GaussianBlur(cv2.morphologyEx(img, cv2.MORPH_OPEN, kernel), (3, 3), 0)


def prepare(frame):
    width = round(frame.shape[1] * HEIGHT / frame.shape[0])
    small = cv2.resize(frame, (width, HEIGHT), interpolation=cv2.INTER_AREA)
    return remove_rain(cv2.cvtColor(small, cv2.COLOR_BGR2LAB))


def camera_move(a, b):
    """Follow points across the whole picture to find slide, zoom and turn."""
    ga, gb = a[:, :, 0], b[:, :, 0]
    points = cv2.goodFeaturesToTrack(ga, 600, 0.005, 7)
    if points is None or len(points) < 20:
        return None, 0.0
    moved, ok, _ = cv2.calcOpticalFlowPyrLK(ga, gb, points, None, winSize=(21, 21), maxLevel=4)
    ok = ok.ravel() == 1
    if ok.sum() < 20:
        return None, 0.0
    matrix, inliers = cv2.estimateAffinePartial2D(points[ok], moved[ok], ransacReprojThreshold=0.7)
    if matrix is None:
        return None, 0.0
    return matrix, float(inliers.mean())


def distance(a, b):
    # Colour difference; lightness counts a little less than colour
    d = a.astype(np.float32) - b.astype(np.float32)
    d -= np.median(d, axis=(0, 1))  # ignore overall flicker
    return np.sqrt((d * d).sum(axis=2))


def with_slack(a, b):
    """Difference after letting each pixel wobble by one step, so soft edges don't count."""
    best = None
    for dy, dx in ((0, 0), (0, 1), (0, -1), (1, 0), (-1, 0)):
        d = distance(a, np.roll(b, (dy, dx), (0, 1)))
        best = d if best is None else np.minimum(best, d)
    return best


def biggest_patch(left, level):
    """Size of the largest single area that changed, such as a talking mouth."""
    count, _, sizes, _ = cv2.connectedComponentsWithStats((left > level).astype(np.uint8))
    return sizes[1:, 4].max() / left.size * 100 if count > 1 else 0.0


def compare(a, b):
    h, w = a.shape[:2]
    still = with_slack(a, b)
    matrix, agree = camera_move(a, b)
    pan = 0.0
    follow = still
    if matrix is not None:
        flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
        lined_up = cv2.warpAffine(b, matrix, (w, h), flags=flags, borderMode=cv2.BORDER_REPLICATE)
        follow = with_slack(a, lined_up)
        corner = matrix @ np.array([w / 2, h / 2, 1])
        pan = float(np.hypot(corner[0] - w / 2, corner[1] - h / 2))
    # A held drawing either stays put or moves with the camera, so take the better match
    left = np.minimum(still, follow)
    strongest = cv2.blur(left, (9, 9))
    left = cv2.blur(left, (5, 5))
    edge = round(h * 0.06)
    strongest = strongest[edge:-edge, edge:-edge]
    left, still, follow = (x[edge:-edge, edge:-edge] for x in (left, still, follow))
    return [left.mean(), np.percentile(left, 90), np.percentile(left, 98), np.percentile(left, 99.7),
            (left > 6).mean() * 100, (left > 12).mean() * 100, (left > 25).mean() * 100,
            still.mean(), follow.mean(), min(pan, 40), agree,
            strongest.max(), biggest_patch(left, 8), biggest_patch(left, 16)]


NAMES = ["mean", "p90", "p98", "p99.7", "over6", "over12", "over25", "still", "follow", "pan", "agree",
         "strongest", "patch8", "patch16"]


def measure(frames):
    ready = [prepare(f) for f in frames]
    return np.array([compare(ready[i - 1], ready[i]) for i in range(1, len(ready))], np.float32)
