"""Case 6, step 1: fit the short-rains outlook model and save it as a versioned file (model.json).

OND rainfall over semi-arid eastern Kenya (CHIRPS, mm) = a + b * ONI for Jul-Aug-Sep (deg C), 1981-2024.
Skill is reported out of sample (leave-one-out), because in-sample fit flatters every model.
"""

import csv
import json
import math
import sys
from pathlib import Path
from statistics import mean, stdev

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import DATA  # noqa: E402

rain = {
    (int(r["year"]), int(r["month"])): float(r["rain_mm"])
    for r in csv.DictReader((DATA / "chirps_eastern_kenya_monthly_1981_2024.csv").open())
}
oni = {
    (int(r["year"]), int(r["month"])): r["oni_c"]
    for r in csv.DictReader((DATA / "nino34_ersst_v5_1950_2025.csv").open())
}
years = list(range(1981, 2025))
x = [float(oni[(y, 8)]) for y in years]  # JAS: the value centred on August
y = [sum(rain[(yr, m)] for m in (10, 11, 12)) for yr in years]


def fit(xs, ys):
    mx, my = mean(xs), mean(ys)
    b = sum((a - mx) * (c - my) for a, c in zip(xs, ys, strict=False)) / sum(
        (a - mx) ** 2 for a in xs
    )
    return my - b * mx, b


a, b = fit(x, y)
resid = [yi - (a + b * xi) for xi, yi in zip(x, y, strict=False)]
loo = [fit(x[:i] + x[i + 1 :], y[:i] + y[i + 1 :]) for i in range(len(x))]
pred_cv = [ai + bi * xi for (ai, bi), xi in zip(loo, x, strict=False)]
r_cv = sum(
    (p - mean(pred_cv)) * (o - mean(y)) for p, o in zip(pred_cv, y, strict=False)
) / math.sqrt(sum((p - mean(pred_cv)) ** 2 for p in pred_cv) * sum((o - mean(y)) ** 2 for o in y))
clim = sorted(yy for yy, yr in zip(y, years, strict=False) if 1991 <= yr <= 2020)
model = {
    "model": "short-rains-outlook",
    "version": "1.0.0",
    "target": "Oct-Dec rainfall total, mm, area mean over 37.5-40.5E, 3.5S-0.5N (CHIRPS v3)",
    "predictor": "ONI for Jul-Aug-Sep, deg C (ERSST v5, 1991-2020 base)",
    "trained_on": f"{years[0]}-{years[-1]}",
    "n": len(years),
    "intercept_mm": round(a, 2),
    "slope_mm_per_c": round(b, 2),
    "residual_sd_mm": round(stdev(resid), 2),
    "normal_1991_2020_mm": round(mean(clim), 2),
    "tercile_bounds_mm": [
        round(clim[len(clim) // 3 - 1], 2),
        round(clim[2 * len(clim) // 3 - 1], 2),
    ],
    "skill": {
        "r_in_sample": round(
            math.sqrt(1 - sum(e * e for e in resid) / sum((o - mean(y)) ** 2 for o in y)), 3
        ),
        "r_leave_one_out": round(r_cv, 3),
        "rmse_leave_one_out_mm": round(
            math.sqrt(mean([(p - o) ** 2 for p, o in zip(pred_cv, y, strict=False)])), 1
        ),
    },
}
path = Path(__file__).resolve().parent / "model.json"
path.write_text(json.dumps(model, indent=2) + "\n")
print(json.dumps(model, indent=2))
