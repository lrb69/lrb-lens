"""Extra measurements for fire, smoke and dark scenes.

Flames change on every frame, even when the character is one held drawing. But characters are drawn with
dark outlines and fire usually isn't, so this measures the outlines, and the parts that aren't fire-coloured.
"""
import cv2
import numpy as np

from lens.measure import HEIGHT, camera_move, with_slack

BLOCK = 20  # the picture is also checked in squares this big


def prepare(frame):
    """The picture, where it is fire-coloured, and where its thin dark lines are."""
    width = round(frame.shape[1] * HEIGHT / frame.shape[0])
    small = cv2.resize(frame, (width, HEIGHT), interpolation=cv2.INTER_AREA)
    lab = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2LAB), (3, 3), 0)
    hue, strength, light = cv2.split(cv2.cvtColor(small, cv2.COLOR_BGR2HSV))
    fire = (((hue <= 35) | (hue >= 172)) & (strength > 110) & (light > 150)).astype(np.uint8)
    fire = cv2.dilate(cv2.morphologyEx(fire, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)), np.ones((7, 7), np.uint8))
    lines = cv2.morphologyEx(lab[..., 0], cv2.MORPH_BLACKHAT, np.ones((9, 9), np.uint8)) > 18
    return lab, fire > 0, lines


def in_blocks(mask):
    height, width = (side // BLOCK * BLOCK for side in mask.shape)
    return mask[:height, :width].reshape(height // BLOCK, BLOCK, width // BLOCK, BLOCK).sum((1, 3))


def compare(before, after):
    (a, fire_a, lines), (b, fire_b, _) = before, after
    height, width = a.shape[:2]
    left, fire = with_slack(a, b), fire_a | fire_b
    matrix, _ = camera_move(a, b)
    if matrix is not None:  # line the frames up, in case only the camera moved
        back = cv2.WARP_INVERSE_MAP
        lined_up = cv2.warpAffine(b, matrix, (width, height), flags=cv2.INTER_LINEAR | back,
                                  borderMode=cv2.BORDER_REPLICATE)
        left = np.minimum(left, with_slack(a, lined_up))
        fire = fire | (cv2.warpAffine(fire_b.astype(np.uint8), matrix, (width, height),
                                      flags=cv2.INTER_NEAREST | back) > 0)
    edge = round(height * 0.06)
    left, fire, lines = (x[edge:-edge, edge:-edge] for x in (cv2.blur(left, (3, 3)), fire, lines))
    calm = ~fire
    lines = lines & calm

    def share(where, level):
        return float((left[where] > level).mean() * 100) if where.sum() > 200 else 0.0

    def busy_blocks(where, enough, part):
        size, changed = in_blocks(where), in_blocks(where & (left > 12))
        used = size >= enough
        return float((changed[used] / size[used] > part).mean() * 100) if used.sum() >= 4 else 0.0

    return [fire.mean() * 100, share(calm, 12), share(calm, 25), share(lines, 12), share(lines, 25),
            busy_blocks(lines, 12, 0.3), busy_blocks(calm, BLOCK * BLOCK // 2 + 1, 0.15), lines.mean() * 100]
