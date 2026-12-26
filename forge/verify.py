"""Produce a new set of local evidence and compare it to the supplied snapshots."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from forge.desk import ROOT
from forge.evaluation.checks import evaluate
from forge.evaluation.report import generate
from forge.simulation.week import run_week


def main():
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        raise SystemExit("Tests did not pass. Do not connect yet.")
    with TemporaryDirectory() as tmp:
        out = Path(tmp) / "evidence"
        with TemporaryDirectory() as state:
            data = run_week(state, out)
        generate(out)
        evaluate(out)
        different = []
        files = sorted(f.relative_to(out) for f in out.rglob("*") if f.is_file())
        for file in files:
            if (
                not (ROOT / file).is_file()
                or (ROOT / file).read_bytes() != (out / file).read_bytes()
            ):
                different.append(str(file))
        if different:
            raise SystemExit("Generated outputs differ from this snapshot: " + ", ".join(different))
        print(
            f"PASS | {result.testsRun} tests | {len(files)} reproduced files | {data['qualified_calls']} qualified calls"
        )
        print("Local checks only. No Sim Hours run, registration or submission.")


if __name__ == "__main__":
    main()
