"""MYGA scenario and KRD helpers retained from the earlier DV01 example.

Architecture
------------
* A separate ordinary-modelx monthly projection evolves the actual 7-policy
  portfolio under the realized monthly-interpolated scenario.
* Annual opening snapshots feed ordinary per-policy Dynamic Spaces.  Each annual valuation sees only the current annual curve and
  crediting spread; it does not know future outer-loop realizations.
* Sovereign DV01 uses one-sided +1 bp triangular key-rate shocks and reruns the
  full liability projection (behavior + cashflows + discounting).
* CS01 keeps base liability cashflows fixed and applies the same triangular
  +1 bp shape as a zero-rate discount-spread overlay.

The actuarial MYGA formulas are unchanged from the supplied baseline.  Curve construction,
KRD shock construction, and outer-scenario interpolation are deliberately kept
outside the hot loop and passed as already-supported numeric buffers.
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable

import numpy as np

from .myga_portfolio import (
    DEFAULT_REFERENCE_DIR,
    FULL_HORIZON,
    KRD_TENORS,
    N_POLICIES,
    POLICY_TERM_MONTHS,
    STATE_SIZE,
    _switches,
    build_ports,
    curve_yield,
    issue_state,
)

OUTER_YEARS = 10
OUTER_MONTHS = 120
KRD_BP = 1.0e-4


def outer_scenario() -> tuple[np.ndarray, np.ndarray]:
    """Return the explicit 10-point outer scenario.

    Sovereign zero curves are flat at 1%, 2%, ..., 10% at years 0..9.
    Crediting spread is an explicit scenario rising linearly from 50 bp to
    150 bp over those same 10 annual points.
    """
    levels = np.arange(1.0, 11.0, dtype=np.float64) / 100.0
    curves = np.repeat(levels[:, None], len(KRD_TENORS), axis=1)
    spreads = np.linspace(0.005, 0.015, OUTER_YEARS, dtype=np.float64)
    return np.ascontiguousarray(curves), np.ascontiguousarray(spreads)


def monthly_outer_scenario(
    annual_curves: np.ndarray,
    annual_spreads: np.ndarray,
    *,
    months: int = OUTER_MONTHS,
) -> tuple[np.ndarray, np.ndarray]:
    """Linearly interpolate annual scenario points to monthly observation dates.

    The term-structure interpolation *within each curve* remains piecewise-flat
    forward through ``curve_yield``.  This function only interpolates scenario
    evolution through calendar time.  After the last annual point the scenario
    is held flat, which is only relevant after month 108 for the 10-point demo.
    """
    annual_curves = np.asarray(annual_curves, dtype=np.float64)
    annual_spreads = np.asarray(annual_spreads, dtype=np.float64)
    if annual_curves.shape != (OUTER_YEARS, len(KRD_TENORS)):
        raise ValueError("annual_curves must have shape (10, 7)")
    if annual_spreads.shape != (OUTER_YEARS,):
        raise ValueError("annual_spreads must have shape (10,)")

    curves = np.empty((months, len(KRD_TENORS)), dtype=np.float64)
    spreads = np.empty(months, dtype=np.float64)
    for m in range(months):
        y = m / 12.0
        if y >= OUTER_YEARS - 1:
            curves[m] = annual_curves[-1]
            spreads[m] = annual_spreads[-1]
            continue
        lo = int(np.floor(y))
        hi = lo + 1
        w = y - lo
        curves[m] = annual_curves[lo] * (1.0 - w) + annual_curves[hi] * w
        spreads[m] = annual_spreads[lo] * (1.0 - w) + annual_spreads[hi] * w
    return np.ascontiguousarray(curves), np.ascontiguousarray(spreads)


def krd_weight(tau: float, key_index: int) -> float:
    """Triangular KRD weight with flat extrapolation at the 1Y/20Y ends."""
    tau = float(tau)
    key_index = int(key_index)
    nodes = KRD_TENORS
    if not 0 <= key_index < len(nodes):
        raise IndexError("key_index outside KRD node range")

    if key_index == 0:
        if tau <= nodes[0]:
            return 1.0
        if tau >= nodes[1]:
            return 0.0
        return (nodes[1] - tau) / (nodes[1] - nodes[0])

    if key_index == len(nodes) - 1:
        if tau <= nodes[-2]:
            return 0.0
        if tau >= nodes[-1]:
            return 1.0
        return (tau - nodes[-2]) / (nodes[-1] - nodes[-2])

    left = nodes[key_index - 1]
    key = nodes[key_index]
    right = nodes[key_index + 1]
    if tau <= left or tau >= right:
        return 0.0
    if tau <= key:
        return (tau - left) / (key - left)
    return (right - tau) / (right - key)


def shocked_zero_yield(curve_nodes, tau: float, key_index: int, *, bp: float = KRD_BP) -> float:
    """Base flat-forward zero yield plus a triangular zero-rate KRD shock."""
    return curve_yield(curve_nodes, tau) + float(bp) * krd_weight(tau, key_index)


def discount_factor(curve_nodes, tau: float, *, key_index: int | None = None, bp: float = KRD_BP) -> float:
    """Annual-effective zero-rate discount factor, optionally KRD shocked."""
    tau = float(tau)
    if tau <= 0.0:
        return 1.0
    if key_index is None:
        z = curve_yield(curve_nodes, tau)
    else:
        z = shocked_zero_yield(curve_nodes, tau, key_index, bp=bp)
    return float((1.0 + z) ** (-tau))


def forward_yield(
    curve_nodes,
    start_tau: float,
    tenor: float,
    *,
    key_index: int | None = None,
    bp: float = KRD_BP,
) -> float:
    """Annual-effective forward yield implied by today's zero curve.

    ``start_tau`` and ``tenor`` are in years from the valuation date.  A KRD
    shock is first applied to today's zero-yield curve, then the future yield is
    derived from the ratio of shocked discount factors.
    """
    start_tau = float(start_tau)
    tenor = float(tenor)
    if tenor <= 0.0:
        return 0.0
    df0 = discount_factor(curve_nodes, start_tau, key_index=key_index, bp=bp)
    df1 = discount_factor(curve_nodes, start_tau + tenor, key_index=key_index, bp=bp)
    return float((df0 / df1) ** (1.0 / tenor) - 1.0)


def _curve_dependent_paths(
    ports: dict[str, object],
    *,
    start_month: int,
    horizon: int,
    curve_for_t,
    key_index: int | None = None,
    bp: float = KRD_BP,
    forward_project: bool = False,
    reference_dir: Path | None = None,
) -> None:
    """Overwrite curve-dependent prepared arrays in a standard MYGA port set.

    When ``forward_project`` is false, ``curve_for_t(t)`` is interpreted as the
    curve actually observed at projected month ``t`` (used by the realized outer
    roll-forward).  When true, ``curve_for_t(t)`` is today's valuation curve and
    future behavioral rates are derived as forwards from that same current curve.
    """
    reference_dir = Path(reference_dir or DEFAULT_REFERENCE_DIR)
    spec = _switches(reference_dir)
    discount = np.empty(horizon, dtype=np.float64)

    for t in range(horizon):
        curve = np.asarray(curve_for_t(t), dtype=np.float64)
        tau = (t + 1.0) / 12.0
        discount[t] = discount_factor(curve, tau, key_index=key_index, bp=bp)

        month = int(start_month) + t
        if month >= POLICY_TERM_MONTHS:
            continue

        fwd_cache = {}
        if forward_project:
            fwd_start = t / 12.0

            def projected_rate(q):
                q = float(q)
                if q <= 0.0:
                    return 0.0
                if q not in fwd_cache:
                    fwd_cache[q] = forward_yield(
                        curve, fwd_start, q, key_index=key_index, bp=bp
                    )
                return fwd_cache[q]

        for p in range(N_POLICIES):
            j = p * horizon + t
            annual = spec["annual_redeclare"][p] > 0.5
            gp_index = month // 60 + 1
            if annual and month >= 60:
                mva_term = 0.0
                market_tenor = 1.0
            else:
                mva_term = (60 * gp_index - (month + 1)) / 12.0
                market_tenor = (60 * gp_index - month) / 12.0

            if forward_project:
                market_y = projected_rate(market_tenor)
                mva_y = projected_rate(mva_term)
                declaration_y = projected_rate(1.0 if annual else 5.0)
                lock_y = projected_rate(5.0)
            elif key_index is None:
                market_y = curve_yield(curve, market_tenor)
                mva_y = curve_yield(curve, mva_term) if mva_term > 0.0 else 0.0
                declaration_y = curve_yield(curve, 1.0 if annual else 5.0)
                lock_y = curve_yield(curve, 5.0)
            else:
                market_y = shocked_zero_yield(curve, market_tenor, key_index, bp=bp)
                mva_y = shocked_zero_yield(curve, mva_term, key_index, bp=bp) if mva_term > 0.0 else 0.0
                declaration_y = shocked_zero_yield(curve, 1.0 if annual else 5.0, key_index, bp=bp)
                lock_y = shocked_zero_yield(curve, 5.0, key_index, bp=bp)

            ports["market_rate"][j] = market_y
            ports["mva_ref_yield"][j] = mva_y
            ports["declaration_yield"][j] = declaration_y
            ports["mva_lock_yield"][j] = lock_y

    ports["discount_factor"] = np.ascontiguousarray(discount)
    for name in ("market_rate", "mva_ref_yield", "declaration_yield", "mva_lock_yield"):
        ports[name] = np.ascontiguousarray(ports[name], dtype=np.float64)


def build_valuation_ports(
    start_month: int,
    state,
    curve_nodes,
    crediting_spread: float,
    *,
    key_index: int | None = None,
    bp: float = KRD_BP,
    horizon: int = FULL_HORIZON,
    reference_dir: Path | None = None,
) -> dict[str, object]:
    """Build native input buffers for one annual base/KRD valuation.

    The current outer-step zero curve is the only market-curve input.  Discounting
    uses that spot curve; projected future market/MVA/declaration rates are forward
    yields implied by it.  Already locked state is passed unchanged, so the KRD
    shock cannot rewrite historical declarations.
    """
    curve = np.asarray(curve_nodes, dtype=np.float64)
    ports = build_ports(
        start_month,
        state,
        curve,
        float(crediting_spread),
        horizon=horizon,
        reference_dir=reference_dir,
    )
    _curve_dependent_paths(
        ports,
        start_month=start_month,
        horizon=horizon,
        curve_for_t=lambda _t: curve,
        key_index=key_index,
        bp=bp,
        forward_project=True,
        reference_dir=reference_dir,
    )
    return ports


def build_outer_step_ports(
    start_month: int,
    state,
    monthly_curves: np.ndarray,
    monthly_spreads: np.ndarray,
    *,
    reference_dir: Path | None = None,
) -> tuple[dict[str, object], np.ndarray]:
    """Prepared buffers for one absolute-calendar outer projection chunk.

    ``start_month`` is the policy-duration month at the start of the chunk.
    This is essential when the continuous outer projection is split into
    native steps: premium timing, anniversaries, guarantee windows, lapse
    assumptions, mortality ages, withdrawals and maturities must continue on
    the original contract clock rather than restarting at month 0.
    """
    monthly_curves = np.asarray(monthly_curves, dtype=np.float64)
    monthly_spreads = np.asarray(monthly_spreads, dtype=np.float64)
    horizon = int(monthly_spreads.size)
    if horizon <= 0:
        raise ValueError("outer step horizon must be positive")
    ports = build_ports(
        int(start_month),
        state,
        monthly_curves[0],
        float(monthly_spreads[0]),
        horizon=horizon,
        reference_dir=reference_dir,
    )
    _curve_dependent_paths(
        ports,
        start_month=int(start_month),
        horizon=horizon,
        curve_for_t=lambda t: monthly_curves[t],
        key_index=None,
        reference_dir=reference_dir,
    )
    return ports, np.ascontiguousarray(monthly_spreads, dtype=np.float64)


def build_outer_ports(
    state,
    monthly_curves: np.ndarray,
    monthly_spreads: np.ndarray,
    *,
    reference_dir: Path | None = None,
) -> tuple[dict[str, object], np.ndarray]:
    """Prepared buffers for the continuous monthly base projection from issue."""
    return build_outer_step_ports(
        0, state, monthly_curves, monthly_spreads, reference_dir=reference_dir
    )


def rediscount_liability(
    cashflows: Iterable[float],
    curve_nodes,
    *,
    key_index: int | None = None,
    bp: float = KRD_BP,
) -> float:
    """Liability value from fixed cashflows under sovereign/spread zero shock."""
    cf = np.asarray(tuple(cashflows), dtype=np.float64)
    dfs = np.asarray(
        [discount_factor(curve_nodes, (t + 1.0) / 12.0, key_index=key_index, bp=bp)
         for t in range(cf.size)],
        dtype=np.float64,
    )
    return float(-np.dot(cf, dfs))


