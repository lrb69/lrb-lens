"""Saves Koma in the light form that the live website uses:  python -m training.export

Run it after training. It copies the numbers from models/timing_model.pt into models/koma.npz, and checks that
both give the same answers. training/train_fire.py saves the fire version, models/koma_fire.npz, in the same way.
"""
import numpy as np
import torch

from lens import light
from lens.measure import NAMES
from lens.network import MODEL_FILE, decide_with_model


def save_light(model, file):
    numbers = {"middle": model["middle"].numpy(), "spread": model["spread"].numpy(),
               "networks": np.array(len(model["networks"]))}
    for n, network in enumerate(model["networks"]):
        numbers |= {f"{n}.{name}": values.numpy() for name, values in network.items()}
    np.savez_compressed(file, **numbers)


def main():
    save_light(torch.load(MODEL_FILE), light.FILES[False])

    made_up = np.random.default_rng(1).gamma(1, 8, (2000, len(NAMES))).astype(np.float32)
    same = (light.decide(made_up, mouths=False) == decide_with_model(made_up)).mean()
    print(f"Saved {light.FILES[False]}. It agrees with PyTorch on {same:.1%} of 2,000 made-up pairs.")


if __name__ == "__main__":
    main()
