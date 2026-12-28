"""Train a small model to tell a NEW drawing (1) from a HELD drawing (0)."""
import time

import cv2
import numpy as np
import torch
from torch import nn

from data import SIZE, make_dataset

EPOCHS = 8
BATCH = 64
CUTOFF = 0.2  # say "new drawing" from this chance up (chosen on clip sots_034)
WINDOW = cv2.createHanningWindow((SIZE, SIZE), cv2.CV_32F)


def line_up(first, second):
    """Undo a camera move: slide the second frame back over the first."""
    a, b = first.astype(np.float32), second.astype(np.float32)
    (dx, dy), _ = cv2.phaseCorrelate(a, b, WINDOW)
    if max(abs(dx), abs(dy)) > SIZE / 4:
        return second  # too far to be a real camera move
    move = np.float32([[1, 0, -dx], [0, 1, -dy]])
    moved = cv2.warpAffine(b, move, (SIZE, SIZE), borderMode=cv2.BORDER_REPLICATE)
    better = np.abs(a - moved).mean() < np.abs(a - b).mean()
    return moved if better else second


def change(first, second):
    """What changed, measured against the film's own grain and flicker."""
    diff = second - first
    diff = (diff - diff.flatten(1).median(1).values[:, None, None]).abs()
    # The quietest quarter of the frame shows how strong the grain is
    grain = diff.flatten(1).quantile(0.25, dim=1)[:, None, None].clamp(min=1)
    return torch.log1p(diff / grain)


def to_tensor(pairs):
    lined_up = np.stack([line_up(a, b) for a, b in pairs])
    first, second = torch.tensor(pairs).float().unbind(1)
    lined_up = torch.tensor(lined_up).float()
    # Layers 1 and 2: the frames, with brightness and contrast evened out
    frames = torch.stack([first, second], dim=1)
    frames = frames - frames.mean(dim=(2, 3), keepdim=True)
    frames = frames / (frames.std(dim=(1, 2, 3), keepdim=True) + 4)
    # Layers 3 and 4: what changed, before and after undoing the camera move
    changes = torch.stack([change(first, second), change(first, lined_up)], dim=1)
    # Layer 5: the plain difference, for when the whole background is moving
    plain = (frames[:, :1] - frames[:, 1:]).abs()
    return torch.cat([frames, changes, plain], dim=1)


def build_model():
    def block(inputs, outputs, size):
        # Look for patterns, then halve the image size
        return [nn.Conv2d(inputs, outputs, size, padding=size // 2),
                nn.BatchNorm2d(outputs), nn.ReLU(), nn.MaxPool2d(2)]

    return nn.Sequential(
        *block(5, 16, 5), *block(16, 32, 3), *block(32, 64, 3), *block(64, 64, 3),
        # Keep the strongest sign of each pattern, wherever it is in the frame,
        # then turn those into one score: the higher it is, the more likely a new drawing
        nn.AdaptiveMaxPool2d(1),
        nn.Flatten(),
        nn.Dropout(0.2),
        nn.Linear(64, 1),
    )


def difference(pairs):
    # Average change per pixel between the two frames
    return np.abs(pairs[:, 0].astype(int) - pairs[:, 1]).mean(axis=(1, 2))


def report(name, correct, pans):
    still, moving = correct[pans == 0].mean(), correct[pans != 0].mean()
    print(f"{name:<20}{correct.mean():>8.1%}{still:>14.1%}{moving:>16.1%}")


def main():
    torch.manual_seed(0)
    start = time.time()

    print("Making 10,000 training pairs and 2,000 test pairs...")
    train_x, train_y, _ = make_dataset(10000)
    test_x, test_y, test_pans = make_dataset(2000)  # never used for training

    model = build_model()
    y = torch.tensor(train_y).float()
    steps = EPOCHS * -(-len(y) // BATCH)
    optimizer = torch.optim.Adam(model.parameters(), lr=0.001)
    # Take smaller steps towards the end, so training settles down
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, steps)
    loss_fn = nn.BCEWithLogitsLoss()

    for epoch in range(1, EPOCHS + 1):
        total = 0
        for batch in torch.randperm(len(y)).split(BATCH):
            scores = model(to_tensor(train_x[batch.numpy()])).squeeze(1)   # 1. guess
            loss = loss_fn(scores, y[batch])      # 2. measure how wrong it was
            optimizer.zero_grad()
            loss.backward()                       # 3. work out what to change
            optimizer.step()                      # 4. change it slightly
            schedule.step()
            total += loss.item() * len(batch)
        print(f"Epoch {epoch}/{EPOCHS}  loss {total / len(y):.4f}  ({time.time() - start:.0f}s)")

    model.eval()
    with torch.no_grad():
        guesses = torch.cat([torch.sigmoid(model(to_tensor(p)).squeeze(1)) > CUTOFF
                             for p in np.array_split(test_x, 20)]).numpy()

    # The simple rule: "a big difference means a new drawing".
    # It gets the best cut-off we can find on the training pairs.
    train_diff = difference(train_x)
    cutoff = max(np.unique(train_diff), key=lambda c: ((train_diff > c) == train_y).mean())
    rule = difference(test_x) > cutoff

    print(f"\n{'Accuracy':<20}{'All':>8}{'Camera still':>14}{'Camera panning':>16}")
    report("Simple subtraction", rule == test_y, test_pans)
    report("Your model", guesses == test_y, test_pans)

    torch.save(model.state_dict(), "archive/first_model/model.pt")
    print("\nSaved your trained model as model.pt")


if __name__ == "__main__":
    main()
