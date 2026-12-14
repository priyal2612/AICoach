"""Standalone stand-in for knxt.market (Pay Pulse). SAMPLE numbers for local development only - inside KonnectNXT the
coach reads real cohort benchmarks (platform_core/host/market.py). Rupees a year, by role family and experience."""

from __future__ import annotations

from platform_core.host.market import PayBand

# (title words, (min years, p25, p50, p75))
SAMPLE: list[tuple[tuple[str, ...], list[tuple[int, int, int, int]]]] = [
    (("lead", "design"), [(0, 3000000, 3800000, 4800000), (10, 4200000, 5200000, 6500000)]),
    (("design",), [(0, 600000, 900000, 1300000), (3, 1400000, 2000000, 2800000), (6, 2400000, 3200000, 4200000)]),
    (("data", "analyst"), [(0, 450000, 650000, 900000), (3, 900000, 1300000, 1800000)]),
    (("backend",), [(0, 600000, 900000, 1400000), (3, 1400000, 2100000, 3000000), (6, 2800000, 3800000, 5000000)]),
    (("frontend",), [(0, 500000, 800000, 1200000), (3, 1200000, 1800000, 2600000)]),
]


def benchmark(title: str, location: str | None = None, years: int | None = None) -> PayBand:
    low = title.lower()
    for words, bands in SAMPLE:
        if all(w in low for w in words):
            band = [b for b in bands if (years or 0) >= b[0]][-1] if any((years or 0) >= b[0] for b in bands) \
                else bands[0]
            return PayBand(title=title, location=location, years=years, p25=band[1], p50=band[2], p75=band[3],
                           cohort_size=25, estimate_only=False, source="sample")
    return PayBand(title=title, location=location, years=years, source="sample")
