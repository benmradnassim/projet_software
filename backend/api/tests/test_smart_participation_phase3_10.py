import hashlib
import json
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from api.components.participation_intelligente.ml.synthetic.phase3_10.phase3_10 import (
    QR_QUANTILES, SEEDS, _aggregate, run_phase310,
)
from api.components.participation_intelligente.ml.synthetic.phase3_9.phase3_9 import run_phase39


class Phase310Tests(SimpleTestCase):
    def test_qr_quantiles_are_ordered_and_aggregates_are_population_and_sample(self):
        self.assertEqual(QR_QUANTILES, tuple(sorted(QR_QUANTILES)))
        result = _aggregate([1, 2, 3])
        self.assertEqual(result["mean"], 2)
        self.assertAlmostEqual(result["std_population"], (2 / 3) ** 0.5)
        self.assertEqual(result["std_sample"], 1)

    def test_phase310_keeps_source_run_and_hashes_outputs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "smart_participation"
            phase39, _ = run_phase39(root, "run-phase39-reference", seeds=(SEEDS[0],))
            source_manifest_before = (phase39 / "manifest.json").read_bytes()
            output, manifest = run_phase310(root, "run-phase310-test", phase39.name, seeds=(SEEDS[0],))
            self.assertEqual((phase39 / "manifest.json").read_bytes(), source_manifest_before)
            self.assertFalse(manifest["activation_allowed"])
            self.assertEqual(manifest["phase3_9_reference"], phase39.name)
            self.assertEqual({entry["protocol"] for entry in manifest["results"]["attendance"]},
                             {"temporal_future_events", "cold_start_unseen_citizens"})
            self.assertEqual(set(manifest["results"]["qr_security"][0]["quantiles"]), {"0.9", "0.95", "0.98"})
            for name, digest in manifest["file_sha256"].items():
                self.assertEqual(hashlib.sha256((output / name).read_bytes()).hexdigest(), digest)
            detached = (output / "manifest.sha256").read_text(encoding="ascii").split()[0]
            self.assertEqual(detached, hashlib.sha256((output / "manifest.json").read_bytes()).hexdigest())
            self.assertEqual(json.loads((output / "manifest.json").read_text(encoding="utf-8")), manifest)

