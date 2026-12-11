"""The model itself: one pure function over model.json. Imported by the node (in process) and by upstream.py (HTTP)."""

import json
import math
from pathlib import Path

MODEL = json.loads((Path(__file__).resolve().parent / "model.json").read_text())


def _cdf(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def predict(oni_jas: float) -> dict:
    m = MODEL
    mu, sd = m["intercept_mm"] + m["slope_mm_per_c"] * oni_jas, m["residual_sd_mm"]
    lo, hi = m["tercile_bounds_mm"]
    below, above = _cdf((lo - mu) / sd), 1 - _cdf((hi - mu) / sd)
    return {
        "expected_mm": round(max(mu, 0), 1),
        "interval_80_mm": [round(max(mu - 1.2816 * sd, 0), 1), round(mu + 1.2816 * sd, 1)],
        "percent_of_normal": round(100 * mu / m["normal_1991_2020_mm"]),
        "tercile_probability": {
            "below": round(below, 2),
            "near": round(1 - below - above, 2),
            "above": round(above, 2),
        },
        "model_version": m["version"],
    }


INPUT = {
    "type": "object",
    "required": ["oni_jas"],
    "additionalProperties": False,
    "properties": {
        "oni_jas": {
            "type": "number",
            "minimum": -3.5,
            "maximum": 3.5,
            "description": "Oceanic Nino Index for Jul-Aug-Sep, deg C",
        }
    },
}
OUTPUT = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "expected_mm",
        "interval_80_mm",
        "percent_of_normal",
        "tercile_probability",
        "model_version",
    ],
    "properties": {
        "expected_mm": {"type": "number", "minimum": 0},
        "interval_80_mm": {
            "type": "array",
            "items": {"type": "number", "minimum": 0},
            "minItems": 2,
            "maxItems": 2,
        },
        "percent_of_normal": {"type": "integer"},
        "tercile_probability": {
            "type": "object",
            "required": ["below", "near", "above"],
            "properties": {
                k: {"type": "number", "minimum": 0, "maximum": 1}
                for k in ("below", "near", "above")
            },
        },
        "model_version": {"const": MODEL["version"]},
    },
}
