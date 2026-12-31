"""The neural network that decides whether each pair of frames is a new drawing."""
import sys

import numpy as np
import torch
from torch import nn

from lens import MODEL_FILE
from lens.measure import NAMES

REACH = 4       # look at 4 pairs before and 4 pairs after
EPOCHS = 60
MODELS = 5      # train 5 networks and average them, for steadier answers

INPUTS = len(NAMES) * 3 + 1


def windows(measured):
    """For every pair, collect its own measurements and those of its neighbours."""
    x = np.log(np.maximum(measured, 0) + 0.03)  # keeps tiny changes visible
    count = len(x)
    near = [x[max(0, i - REACH):i + REACH + 1] for i in range(count)]
    quietest = np.array([n.min(0) for n in near])
    busiest = np.array([n.max(0) for n in near])
    # The measurement itself, and how it compares with the quietest and busiest nearby
    x = np.concatenate([x, x - quietest, busiest - x], axis=1)
    places = np.arange(count)[:, None] + np.arange(-REACH, REACH + 1)
    inside = ((places >= 0) & (places < count))[..., None]  # marks the ends of the clip
    return np.concatenate([x[places.clip(0, count - 1)], inside], axis=2).astype(np.float32)


def build_network(inputs=INPUTS):     # the fire version has 8 more measurements, so it has more inputs
    return nn.Sequential(
        # Look for rhythms, such as busy-quiet-busy, across neighbouring pairs
        nn.Conv1d(inputs, 24, 3, padding=1), nn.ReLU(),
        nn.Conv1d(24, 24, 3, padding=1), nn.ReLU(),
        nn.Flatten(), nn.Dropout(0.3),
        nn.Linear(24 * (2 * REACH + 1), 1),
    )


def train_one(x, y, weights, seed):
    torch.manual_seed(seed)
    network = build_network(x.shape[1])
    optimizer = torch.optim.AdamW(network.parameters(), lr=0.002, weight_decay=0.01)
    loss_fn = nn.BCEWithLogitsLoss(reduction="none")
    for _ in range(EPOCHS):
        for batch in torch.randperm(len(x)).split(32):
            noisy = x[batch] + 0.05 * torch.randn_like(x[batch])  # helps it generalise
            loss = (loss_fn(network(noisy).squeeze(1), y[batch]) * weights[batch]).mean()
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
    return network.eval()


def train_on(clips):
    x = np.concatenate([c["x"] for c in clips])
    y = np.concatenate([c["y"] for c in clips])
    # Every clip counts equally, however long it is
    weights = np.concatenate([np.full(len(c["y"]), 1 / len(c["y"])) for c in clips])
    middle, spread = x.mean((0, 1)), x.std((0, 1)) + 1e-2
    data = torch.tensor((x - middle) / spread).transpose(1, 2)
    answers = torch.tensor(y).float()
    weights = torch.tensor(weights / weights.mean()).float()
    networks = [train_one(data, answers, weights, seed) for seed in range(MODELS)]
    return {"names": NAMES, "middle": torch.tensor(middle), "spread": torch.tensor(spread),
            "networks": [n.state_dict() for n in networks]}


def predict(model, measured_windows):
    x = (torch.tensor(measured_windows) - model["middle"]) / model["spread"]
    chances = []
    for weights in model["networks"]:
        network = build_network(x.shape[2])
        network.load_state_dict(weights)
        with torch.no_grad():
            chances.append(torch.sigmoid(network.eval()(x.transpose(1, 2)).squeeze(1)))
    return (torch.stack(chances).mean(0) > 0.5).numpy()


def decide_with_model(measured):
    model = torch.load(MODEL_FILE)
    if model.get("names") != NAMES:
        sys.exit("Your saved model is from an older version. Run training/train.py to make a new one.")
    # If nothing rises above video noise, the drawing must be held
    frozen = (measured[:, NAMES.index("p99.7")] < 2.5) & (measured[:, NAMES.index("patch8")] == 0)
    return predict(model, windows(measured)) & ~frozen
