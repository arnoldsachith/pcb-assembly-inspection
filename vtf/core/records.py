"""Task records, seeding and hashing shared by every plug-in."""
from __future__ import annotations

import hashlib
import json
import random
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from .schemas import prompt_block


def rng_for(*parts) -> random.Random:
    """Deterministic RNG from any tuple of seed parts (never Python's salted hash())."""
    h = hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()
    return random.Random(int(h[:16], 16))


def spec_hash(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def pixel_hash(path) -> str:
    """Hash of decoded pixels (PNG compression can differ across platforms; pixels must not)."""
    a = np.asarray(Image.open(path).convert("RGB"))
    return hashlib.sha256(a.tobytes() + str(a.shape).encode()).hexdigest()


@dataclass
class Task:
    task_id: str
    family: str
    family_version: str
    seed: int
    level: int
    question_type: str
    schema: str
    question: str                 # the full prompt text sent to the model (question + JSON format)
    images: list                  # relative paths, in the order they are sent
    answer: dict                  # reference answer in the schema's JSON shape
    spec_file: str                # relative path of the saved spec (the truth)
    meta: dict = field(default_factory=dict)
    hashes: dict = field(default_factory=dict)

    def to_json(self):
        return asdict(self)


def build_prompt(question: str, schema: str) -> str:
    return f"{question}\n\n{prompt_block(schema)}"


def write_tasks(tasks, out_dir: Path):
    out_dir = Path(out_dir)
    with open(out_dir / "tasks.jsonl", "w", encoding="utf-8") as f:
        for t in tasks:
            f.write(json.dumps(t.to_json(), ensure_ascii=False) + "\n")


def read_tasks(out_dir: Path):
    with open(Path(out_dir) / "tasks.jsonl", encoding="utf-8") as f:
        return [Task(**json.loads(line)) for line in f if line.strip()]
