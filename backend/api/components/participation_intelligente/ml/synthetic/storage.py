"""Atomic JSONL dataset and provenance manifest writer for synthetic-only paths."""

import hashlib
import json
import os
from pathlib import Path
import tempfile

from . import GENERATOR_VERSION


DATASET_NAMES = {"attendance", "capacity", "qr_security", "organizer_insights"}


def write_experiment(output_dir, datasets, *, seed, parameters):
    output_dir = Path(output_dir).resolve()
    if not output_dir.name.startswith("run-"):
        raise ValueError("Le dossier d'expérience doit être un nouveau dossier run-* dédié.")
    if output_dir.exists():
        raise FileExistsError(f"Le dossier d'expérience existe déjà: {output_dir}")
    if set(datasets) != DATASET_NAMES:
        raise ValueError("Il faut exactement un jeu par module AI Smart Participation.")
    output_dir.mkdir(parents=True, exist_ok=False)
    files = {}
    try:
        for name in sorted(DATASET_NAMES):
            dataset = datasets[name]
            if dataset.get("origin") != "synthetic" or dataset.get("module") != name:
                raise ValueError(f"Provenance ou module incorrect pour {name}.")
            filename = f"{name}.jsonl"
            payload = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
                              for row in dataset["rows"]).encode("utf-8")
            _atomic_write(output_dir / filename, payload)
            files[filename] = {"sha256": hashlib.sha256(payload).hexdigest(),
                               "bytes": len(payload), "records": len(dataset["rows"])}
        manifest = {"origin": "synthetic", "generator_version": GENERATOR_VERSION,
                    "seed": seed, "parameters": parameters,
                    "datasets": {name: {"file": f"{name}.jsonl", "records": datasets[name]["count"]}
                                 for name in sorted(DATASET_NAMES)},
                    "files": files}
        _atomic_write(output_dir / "manifest.json",
                      (json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8"))
        return manifest
    except Exception:
        # This directory is created exclusively by this call and is not user data.
        for path in output_dir.iterdir():
            path.unlink()
        output_dir.rmdir()
        raise


def _atomic_write(path, payload):
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)

