"""Domain packs: the ONLY place an image family lives.

A domain pack is one folder under vtf/plugins/<name>/ with
  domain.json   the configuration: levels (difficulty dials), fault types, colour styles,
                question types with their JSON answer forms, twin kinds
  plugin.py     five functions the nine stations call:
                  make(seed, level)                -> (dials, reference, inspected, faults)   station 1
                  draw(scene, style)               -> PIL image                               station 2
                  ask(ctx)                         -> list of Task                            station 3
                  check(reference, img_ref, img_ins, style) -> (faults, notes)                station 4
                  twin(ctx, base_tasks)            -> list of Task                            station 7
                and, optionally,
                  plant_unlogged(inspected)        -> inspected with one extra, unlogged fault (self-test)
                  report_sections(ctx), performance_sections(ctx)   extra domain-specific tables

The stations themselves (core/factory.py, cli.py, scoring, practice, leak check, evaluation, report) never import a
domain directly; they load it by name with load_domain().
"""
from __future__ import annotations

import importlib
import json
from functools import lru_cache
from pathlib import Path

PLUGINS = Path(__file__).resolve().parent.parent / "plugins"
REQUIRED = ("make", "draw", "ask", "check", "twin")


def _tuples(x):
    """JSON has no tuples; colours must be tuples for Pillow."""
    return {k: {kk: tuple(vv) if isinstance(vv, list) else vv for kk, vv in v.items()} for k, v in x.items()}


@lru_cache(maxsize=None)
def read_config(name: str) -> dict:
    cfg = json.loads((PLUGINS / name / "domain.json").read_text(encoding="utf-8"))
    cfg["levels"] = {int(k): v for k, v in cfg["levels"].items()}
    cfg["styles"] = _tuples(cfg.get("styles", {}))
    return cfg


def list_domains() -> list:
    return sorted(p.parent.name for p in PLUGINS.glob("*/domain.json"))


class Domain:
    def __init__(self, name: str):
        self.name = name
        self.config = read_config(name)
        self.module = importlib.import_module(f"vtf.plugins.{name}.plugin")
        missing = [f for f in REQUIRED if not callable(getattr(self.module, f, None))]
        if missing:
            raise TypeError(f"domain {name!r}: plugin.py must define {', '.join(missing)}")

    def __getattr__(self, item):               # make, draw, ask, check, twin, plant_unlogged, ...
        return getattr(self.module, item)

    @property
    def version(self):
        return self.config["version"]

    def board_id(self, seed: int, level: int) -> str:
        return f"{self.config['id_prefix']}_L{level}_s{seed:05d}"


@lru_cache(maxsize=None)
def load_domain(name: str) -> Domain:
    return Domain(name)
