"""Stations 1-4 and 7 for ANY domain: blueprint -> draw -> pixel check -> questions -> twins.

This file never changes when a new domain is added: it only calls the domain's five functions.
"""
from __future__ import annotations

import json
from pathlib import Path

from .domain import load_domain
from .records import pixel_hash, spec_hash


def build_board(domain_name: str, seed: int, level: int, out_dir: Path, style: str | None = None, twins: bool = True):
    """Build one board and its questions. Returns (tasks, board_record) or (None, rejection_record)."""
    D = load_domain(domain_name)
    style = style or D.config["default_style"]
    out_dir = Path(out_dir)
    (out_dir / "images").mkdir(parents=True, exist_ok=True)
    (out_dir / "specs").mkdir(parents=True, exist_ok=True)

    # station 1 - blueprint
    dials, reference, inspected, faults = D.make(seed, level)
    bid = D.board_id(seed, level)
    # station 2 - draw
    img_ref, img_ins = D.draw(reference, style), D.draw(inspected, style)
    # station 4 - pixel check: re-derive the faults from pixels only; reject the board on any disagreement
    derived, notes = D.check(reference, img_ref, img_ins, style)
    key = sorted((d["ref"], d["type"]) for d in faults)
    if sorted((d["ref"], d["type"]) for d in derived) != key:
        return None, {"board": bid, "reason": "pixel checker disagrees", "planted": key,
                      "derived": [(d["ref"], d["type"]) for d in derived], "notes": notes}

    names = {"ref": f"images/{bid}_ref.png", "ins": f"images/{bid}_ins.png"}
    img_ref.save(out_dir / names["ref"]); img_ins.save(out_dir / names["ins"])
    spec = {"family": D.name, "version": D.version, "seed": seed, "level": level, "dials": dials, "style": style,
            "reference": reference, "inspected": inspected, "defects": faults, "pixel_check": derived}
    spec_file = f"specs/{bid}.json"
    (out_dir / spec_file).write_text(json.dumps(spec, indent=1, default=str))
    hashes = {"spec": spec_hash(spec), "ref_pixels": pixel_hash(out_dir / names["ref"]),
              "ins_pixels": pixel_hash(out_dir / names["ins"])}
    meta = {"board": bid, "n_parts": len(reference.get("parts", [])), "n_defects": len(faults),
            "defect_types": sorted({d["type"] for d in faults}), "dials": dials}

    ctx = dict(bid=bid, seed=seed, level=level, dials=dials, reference=reference, inspected=inspected,
               faults=faults, style=style, names=names, spec_file=spec_file, meta=meta, hashes=hashes, out_dir=out_dir)
    # station 3 - questions with answer keys taken from the blueprint
    tasks = D.ask(ctx)
    # station 7 - twins (each one pixel-checked again inside the domain)
    if twins:
        tasks += D.twin(ctx, tasks)
    return tasks, {"board": bid, "ok": True}
