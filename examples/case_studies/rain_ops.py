"""Season totals, normals, ranks, trend tests and correlations for monthly series. Standard library only."""

from __future__ import annotations

import csv
import math
import random
from pathlib import Path
from statistics import mean, stdev

SEASONS = {"MAM": (3, 4, 5), "OND": (10, 11, 12), "annual": tuple(range(1, 13))}
BASE = (1991, 2020)


def load_monthly(path: Path, value: str = "rain_mm") -> dict[tuple[int, int], float]:
    return {
        (int(r["year"]), int(r["month"])): float(r[value])
        for r in csv.DictReader(path.open())
        if r[value] != ""
    }


def season_totals(monthly, season: str) -> dict[int, float]:
    months = SEASONS[season]
    years = sorted({y for y, _ in monthly})
    return {
        y: round(sum(monthly[(y, m)] for m in months), 2)
        for y in years
        if all((y, m) in monthly for m in months)
    }


def normal(totals: dict[int, float], base=BASE) -> tuple[float, float]:
    vals = [v for y, v in totals.items() if base[0] <= y <= base[1]]
    return mean(vals), stdev(vals)


def sen_slope(xs, ys) -> float:
    """Median of all pairwise slopes (robust to outliers)."""
    s = sorted(
        (ys[j] - ys[i]) / (xs[j] - xs[i])
        for i in range(len(xs))
        for j in range(i + 1, len(xs))
        if xs[j] != xs[i]
    )
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def mann_kendall_p(ys) -> float:
    """Two-sided p-value of the Mann-Kendall trend test (normal approximation, no tie correction)."""
    n = len(ys)
    s = sum((ys[j] > ys[i]) - (ys[j] < ys[i]) for i in range(n) for j in range(i + 1, n))
    var = n * (n - 1) * (2 * n + 5) / 18
    z = 0.0 if s == 0 else (s - math.copysign(1, s)) / math.sqrt(var)
    return 2 * (1 - 0.5 * (1 + math.erf(abs(z) / math.sqrt(2))))


def ols_slope(xs, ys) -> float:
    mx, my = mean(xs), mean(ys)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=False)) / sum(
        (x - mx) ** 2 for x in xs
    )


def pearson(xs, ys) -> float:
    mx, my = mean(xs), mean(ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=False))
    return sxy / math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys))


def permutation_p(xs, ys, n: int = 10000, seed: int = 42) -> float:
    """Two-sided p-value of r by shuffling ys; a fixed seed makes it reproducible."""
    r0, rng, ys, hits = abs(pearson(xs, ys)), random.Random(seed), list(ys), 0
    for _ in range(n):
        rng.shuffle(ys)
        hits += abs(pearson(xs, ys)) >= r0
    return (hits + 1) / (n + 1)
