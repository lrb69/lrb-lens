"""Makes practice frame pairs that look more like real animation.

label 1 = new drawing, label 0 = held drawing (even if the camera moves)
"""
import cv2
import numpy as np

SIZE = 128         # what the model sees
BIG = SIZE * 2     # we draw larger, then shrink, like real video
EDGE = 32          # spare background around the frame, so it can slide
UNIT = BIG / 192   # keeps the figures the same size if SIZE changes
rng = np.random.default_rng(0)


def make_background():
    # Soft painted shapes, plus a few hard-edged props such as poles and walls
    cells = int(rng.integers(3, 14))
    small = rng.integers(20, 236, (cells, cells)).astype(np.uint8)
    side = BIG + 2 * EDGE
    img = cv2.resize(small, (side, side), interpolation=cv2.INTER_CUBIC)
    if rng.random() < 0.5:  # rough detail, such as rocks or leaves
        cells = int(rng.integers(20, 70))
        rough = rng.normal(0, rng.uniform(10, 45), (cells, cells)).astype(np.float32)
        rough = cv2.resize(rough, (side, side), interpolation=cv2.INTER_CUBIC)
        img = np.clip(img + rough, 0, 255).astype(np.uint8)
    for _ in range(rng.integers(0, 5)):
        a, b = rng.integers(0, side, (2, 2)).tolist()
        cv2.line(img, a, b, int(rng.integers(0, 256)), int(rng.integers(2, 30)), cv2.LINE_AA)
    return img


def make_character():
    # Random size, place, thickness and shades, so no two look alike
    return {
        "scale": np.exp(rng.uniform(np.log(0.6), np.log(4.5))) * UNIT,  # tiny to very close up
        "place": rng.uniform([-0.1, 0.2], [1.1, 1.0]) * BIG,  # often partly out of frame
        "thick": rng.uniform(6, 16),
        "shades": rng.integers(0, 256, 7).tolist(),
        "line": int(rng.integers(0, 60)),
    }


def random_pose():
    # Lean, head, then upper and lower angles for two arms and two legs
    low = [-25, -20, 100, 60, -80, -80, 95, 70, 35, 40]
    high = [25, 20, 260, 280, 80, 100, 145, 150, 85, 110]
    return rng.uniform(low, high)


def next_drawing(pose):
    if rng.random() < 0.2:  # nearly the same drawing, with trembling lines
        return pose + rng.normal(0, rng.uniform(0.8, 2.5), len(pose)), rng.normal(0, 1.2, 2)
    # Sometimes the whole body moves, sometimes only an arm or the head
    amount = np.exp(rng.uniform(np.log(5), np.log(35)))
    moving = rng.random(len(pose)) < rng.choice([0.25, 0.6, 1.0])
    moving[rng.integers(len(pose))] = True
    change = rng.choice([-1, 1], len(pose)) * rng.uniform(0.6, 1.2, len(pose)) * amount
    return pose + change * moving, rng.normal(0, amount / 8, 2)


def step(start, angle, length):
    a = np.radians(angle)
    return start + length * np.array([np.cos(a), np.sin(a)])


def look_at(background, pan, zoom=1.0, turn=0.0):
    # Slide, zoom and turn the background, like a moving camera
    middle = background.shape[0] / 2
    move = cv2.getRotationMatrix2D((middle, middle), turn, zoom)
    move[:, 2] -= EDGE + pan
    return cv2.warpAffine(background, move, (BIG, BIG), borderMode=cv2.BORDER_REFLECT)


def draw(character, pose, shift, view, character_pan):
    img = view.copy()
    s, shades = character["scale"], character["shades"]
    hip = character["place"] + shift - character_pan
    neck = step(hip, -90 + pose[0], 34 * s)
    thick = character["thick"] * s

    def limb(a, b, shade, width):
        a, b = a.round().astype(int).tolist(), b.round().astype(int).tolist()
        cv2.line(img, a, b, character["line"], round(width) + 4, cv2.LINE_AA)
        cv2.line(img, a, b, shade, max(1, round(width)), cv2.LINE_AA)

    for i, start in enumerate([neck, neck, hip, hip]):
        joint = step(start, pose[2 + 2 * i], 19 * s)
        end = step(joint, pose[3 + 2 * i], 19 * s)
        limb(joint, end, shades[i], thick * 0.7)
        limb(start, joint, shades[i], thick * 0.8)
    limb(neck, hip, shades[4], thick * 1.5)
    head = step(neck, -90 + pose[0] + pose[1], 14 * s)
    centre = head.round().astype(int).tolist()
    cv2.circle(img, centre, round(11 * s) + 2, character["line"], -1, cv2.LINE_AA)
    cv2.circle(img, centre, round(11 * s), shades[5], -1, cv2.LINE_AA)
    eye = step(head, pose[1], 5 * s).round().astype(int).tolist()
    cv2.circle(img, eye, max(1, round(2.5 * s)), shades[6], -1, cv2.LINE_AA)
    return img


def make_prop():
    # A pole or beam in front of the action
    x, lean = rng.uniform(0, BIG), rng.uniform(-60, 60)
    return x, lean, int(rng.integers(6, 50)), int(rng.integers(0, 256))


def draw_prop(img, prop, pan):
    x, lean, width, shade = prop
    top, bottom = round(x + lean - pan[0]), round(x - lean - pan[0])
    cv2.line(img, (top, -10), (bottom, BIG + 10), shade, width, cv2.LINE_AA)


def draw_again(character, pose, shift, view, prop):
    # The new drawing without any camera move, to check the change is visible
    still = np.zeros(2)
    img = draw(character, pose, shift, view, still)
    if prop:
        draw_prop(img, prop, still)
    return img


def add_rain(img, amount, angle):
    # Thin see-through streaks, different on every frame
    streaks = img.copy()
    for _ in range(amount):
        x, y = rng.integers(-20, BIG + 20, 2).tolist()
        length = int(rng.integers(20, BIG))
        end = (x + round(angle * length), y + length)
        cv2.line(streaks, (x, y), end, int(rng.integers(150, 256)), 1, cv2.LINE_AA)
    strength = rng.uniform(0.1, 0.4)
    return cv2.addWeighted(streaks, strength, img, 1 - strength, 0)


def film_look(images):
    # Both frames share the same lighting, but grain and flicker differ
    contrast = rng.uniform(0.1, 1.0)
    brightness = rng.uniform(0, 255 * (1 - contrast)) * rng.choice([0.1, 1])
    crush = rng.uniform(0, 90) if rng.random() < 0.3 else 0  # shadows that turn solid black
    grain, flicker = rng.uniform(0.3, 4), rng.uniform(0, 0.08)
    quality = int(rng.integers(35, 95))
    result = []
    for img in images:
        img = cv2.resize(img, (SIZE, SIZE), interpolation=cv2.INTER_AREA).astype(np.float32)
        img = np.maximum(img - crush, 0)
        img = (img * contrast + brightness) * (1 + rng.normal(0, flicker))
        img += rng.normal(0, grain, img.shape)
        img = np.clip(img, 0, 255).astype(np.uint8)
        for _ in range(rng.integers(0, 3)):  # dust specks
            speck = rng.integers(0, SIZE, 2).tolist()
            cv2.circle(img, speck, 0, int(rng.integers(0, 256)), -1)
        if rng.random() < 0.15:  # a thin vertical scratch
            x, y = rng.integers(0, SIZE, 2).tolist()
            cv2.line(img, (x, y), (x, y + int(rng.integers(5, SIZE))), int(rng.integers(0, 256)), 1)
        _, buffer = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
        result.append(cv2.imdecode(buffer, cv2.IMREAD_GRAYSCALE))
    return np.stack(result)


def make_pair():
    background, character, pose = make_background(), make_character(), random_pose()
    is_new = int(rng.integers(0, 2))
    next_pose, shift = next_drawing(pose) if is_new else (pose, np.zeros(2))
    prop = make_prop() if rng.random() < 0.4 else None

    still = np.zeros(2)
    pan, character_pan, zoom, turn = still, still, 1.0, 0.0
    camera = rng.choice(["still", "slide", "background"], p=[0.45, 0.2, 0.35])
    if camera != "still":
        # Most camera moves are slow, a few are fast
        pan = (rng.normal(0, 5, 2) * UNIT).clip(-20, 20)
    if camera == "slide":  # everything slides together
        character_pan = pan
    elif camera == "background":  # the scene moves behind the character
        zoom, turn = 1 + rng.normal(0, 0.015), rng.normal(0, 0.8)

    view = look_at(background, still)
    first = draw(character, pose, still, view, still)
    second = draw(character, next_pose, shift, look_at(background, pan, zoom, turn), character_pan)
    if prop:  # things close to the camera slide further than the rest
        speed = rng.uniform(1, 2)
        draw_prop(first, prop, still)
        draw_prop(second, prop, pan * speed)

    if is_new and cv2.absdiff(first, draw_again(character, next_pose, shift, view, prop)).max() < 40:
        return make_pair()  # the change is hidden, so nobody could see it
    if rng.random() < 0.3:
        amount, angle = int(rng.integers(5, 60)), rng.uniform(-0.3, 0.3)
        first, second = add_rain(first, amount, angle), add_rain(second, amount, angle)
    return film_look([first, second]), is_new, int(camera != "still")


def make_dataset(count):
    pairs, labels, pans = zip(*[make_pair() for _ in range(count)])
    return np.array(pairs), np.array(labels), np.array(pans)


if __name__ == "__main__":
    pairs, labels, pans = make_dataset(12)
    rows = [np.hstack([a, b]) for a, b in pairs]
    sheet = np.vstack([np.hstack(rows[i:i + 3]) for i in range(0, 12, 3)])
    cv2.imwrite("preview.png", cv2.resize(sheet, None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST))
    print("Saved preview.png: 4 rows, 3 pairs in each row")
    for i in range(0, 12, 3):
        print("  ".join("NEW " if v else "HELD" for v in labels[i:i + 3]))
