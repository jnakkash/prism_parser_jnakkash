"""Plotted values must not change when the figure look does. Baselines are captured on unchanged code.

Regenerate deliberately with ``python -m testing.test_plot_data_regression --write`` from prism_parser-main.
"""

import json
import sys

from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))  # `python -m testing...` has no testing/ on the path

from plot_snapshot import BASELINES, CASES, snapshot


@pytest.mark.parametrize("case", sorted(CASES))
def test_plot_data_unchanged(case):
    path = BASELINES / f"{case}.json"
    if not path.is_file():
        pytest.skip(f"no baseline for {case}; run python -m testing.test_plot_data_regression --write")
    data = snapshot(case)
    assert data["figures"], f"{case} drew no figure"
    assert data == json.loads(path.read_text(encoding="utf-8"))


def test_every_case_has_a_baseline():
    assert {p.stem for p in BASELINES.glob("*.json")} == set(CASES)


def test_snapshot_is_deterministic():
    assert snapshot("plot_fit_parameters_jitter") == snapshot("plot_fit_parameters_jitter")


if __name__ == "__main__":
    if "--write" not in sys.argv:
        sys.exit("pass --write to regenerate the baselines")
    BASELINES.mkdir(parents=True, exist_ok=True)
    for name in sorted(CASES):
        data = snapshot(name)
        (BASELINES / f"{name}.json").write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        print(f"{name}: {len(data['figures'])} figure(s)")
