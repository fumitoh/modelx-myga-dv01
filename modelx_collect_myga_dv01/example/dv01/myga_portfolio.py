"""MYGA scenario, contract-data and initial-state preparation.

The data preparation arithmetic is retained from the supplied assembly.
The preparation arithmetic is unchanged; model assembly is in model.py.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

N_POLICIES = 7
POLICY_TERM_MONTHS = 480  # issue age 60 to maturity age 100
FULL_HORIZON = POLICY_TERM_MONTHS
NATIVE_ACCEPTANCE_HORIZON = 120
HORIZON = NATIVE_ACCEPTANCE_HORIZON
SNAPSHOT_MONTH = 24
STATE_SIZE = 9

KRD_TENORS = (1.0, 2.0, 3.0, 5.0, 10.0, 15.0, 20.0)

DEFAULT_REFERENCE_DIR = (
    Path(__file__).resolve().parents[1] / "fixed_deferred_annuity"
)

STATE_FIELDS = (
    "av_open",
    "mgsv_open",
    "pols_open",
    "interest_cumulative",
    "interest_ytd_open",
    "prem_accum_gmir_open",
    "free_wd_avail",
    "credit_rate_locked",
    "mva_ref_yield_locked",
)

# Native switch encodings.  Values are deliberately small integers/doubles so
# the hot path never needs strings or Python object dispatch.
FREE_PCT_AV = 0.0
FREE_INTEREST_ONLY = 1.0
MVA_LINEAR = 0.0
MVA_GEOMETRIC = 1.0
MVA_DECLARED_DIFF = 2.0
CAP_SYM_SC = 0.0
CAP_MIN_SC_INTEREST = 1.0
CAP_ASYM_SC_SNFL = 2.0
CAP_GMIR_FLOOR = 3.0
CAP_NONE = 4.0


def crediting_spread_scenario() -> np.ndarray:
    """Agreed explicit outer scenario: 50 bp -> 150 bp over years 0..9."""
    return np.linspace(0.005, 0.015, 10, dtype=np.float64)


def curve_df(curve_nodes, tau: float) -> float:
    """Annual-effective zero curve with piecewise-flat forward interpolation."""
    curve = np.asarray(curve_nodes, dtype=np.float64)
    tau = float(tau)
    if tau <= 0.0:
        return 1.0
    if tau <= 1.0:
        return float((1.0 + curve[0]) ** (-tau))
    dfs = [(1.0 + curve[i]) ** (-KRD_TENORS[i]) for i in range(7)]
    for i in range(1, 7):
        if tau <= KRD_TENORS[i]:
            w = (tau - KRD_TENORS[i - 1]) / (KRD_TENORS[i] - KRD_TENORS[i - 1])
            return float(dfs[i - 1] * (dfs[i] / dfs[i - 1]) ** w)
    # Flat forward extrapolation beyond 20Y using the 15Y-20Y forward.
    return float(dfs[6] * (dfs[6] / dfs[5]) ** ((tau - 20.0) / 5.0))


def curve_yield(curve_nodes, tau: float) -> float:
    tau = float(tau)
    curve = np.asarray(curve_nodes, dtype=np.float64)
    if tau <= 0.0:
        return float(curve[0])
    df = curve_df(curve, tau)
    return float(df ** (-1.0 / tau) - 1.0)


def _product_table(reference_dir: Path) -> pd.DataFrame:
    return pd.read_csv(reference_dir / "model_point_table.csv").sort_values("point_id")


def _switches(reference_dir: Path) -> dict[str, np.ndarray]:
    mp = _product_table(reference_dir)
    free_rule = {"pct_av": FREE_PCT_AV, "interest_only": FREE_INTEREST_ONLY}
    family = {
        "linear_duration": MVA_LINEAR,
        "geometric": MVA_GEOMETRIC,
        "declared_differential": MVA_DECLARED_DIFF,
    }
    cap = {
        "sym_sc": CAP_SYM_SC,
        "min_sc_interest": CAP_MIN_SC_INTEREST,
        "asym_sc_snfl": CAP_ASYM_SC_SNFL,
        "gmir_floor": CAP_GMIR_FLOOR,
        "none": CAP_NONE,
    }
    return {
        "premium": mp["premium"].to_numpy(dtype=np.float64),
        "pols_if_init": mp["pols_if_init"].to_numpy(dtype=np.float64),
        "gmir": mp["gmir"].to_numpy(dtype=np.float64),
        "mgsv_rate": mp["mgsv_rate"].to_numpy(dtype=np.float64),
        "mgsv_charge": mp["mgsv_annual_charge"].to_numpy(dtype=np.float64),
        "mgsv_net_wd": np.asarray(
            [1.0 if x == "net_of_charges" else 0.0 for x in mp["mgsv_wd_convention"]],
            dtype=np.float64,
        ),
        "free_rule": np.asarray([free_rule[x] for x in mp["free_wd_rule"]], dtype=np.float64),
        "free_rate": mp["free_wd_rate"].to_numpy(dtype=np.float64),
        "free_exempt": mp["free_wd_mva_exempt"].astype(float).to_numpy(dtype=np.float64),
        "mva_family": np.asarray([family[x] for x in mp["mva_family"]], dtype=np.float64),
        "mva_cap": np.asarray([cap[x] for x in mp["mva_cap_rule"]], dtype=np.float64),
        "premium_tax": mp["premium_tax_rate"].to_numpy(dtype=np.float64),
        "annual_redeclare": np.asarray(
            [1.0 if x == "annual_redeclare" else 0.0 for x in mp["renewal_architecture"]],
            dtype=np.float64,
        ),
        "wd_schedule_id": mp["wd_schedule_id"].astype(str).to_numpy(),
    }


def issue_state(curve_nodes, crediting_spread: float, *, reference_dir: Path | None = None) -> np.ndarray:
    """Flattened 7 x 9 issue state linked to the current scenario."""
    reference_dir = Path(reference_dir or DEFAULT_REFERENCE_DIR)
    spec = _switches(reference_dir)
    y5 = curve_yield(curve_nodes, 5.0)
    out = np.zeros((N_POLICIES, STATE_SIZE), dtype=np.float64)
    for p in range(N_POLICIES):
        premium = float(spec["premium"][p])
        gmir = float(spec["gmir"][p])
        credit = max(gmir, y5 - float(crediting_spread))
        free = (
            float(spec["free_rate"][p]) * premium
            if spec["free_rule"][p] == FREE_PCT_AV
            else 0.0
        )
        out[p] = (
            premium,
            0.875 * premium,
            float(spec["pols_if_init"][p]),
            0.0,
            0.0,
            premium,
            free,
            credit,
            y5,
        )
    return np.ascontiguousarray(out.reshape(-1))


def _load_mortality(reference_dir: Path) -> dict[tuple[int, str], float]:
    table = pd.read_csv(reference_dir / "mort_table.csv")
    return {(int(row.age), row.sex): float(row.mort_rate) for row in table.itertuples()}


def _load_withdrawals(reference_dir: Path) -> dict[tuple[str, int], float]:
    table = pd.read_csv(reference_dir / "withdrawal_table.csv")
    return {(str(r.wd_schedule_id), int(r.t)): float(r.wd_amount) for r in table.itertuples()}


def _duration_factor_tables(reference_dir: Path):
    table = pd.read_csv(reference_dir / "mva_factor_table.csv").set_index("years_remaining")
    return table["factor_lo"].to_dict(), table["factor_hi"].to_dict(), int(table.index.max())


def _duration_factor(term: float, values: dict[int, float], last: int) -> float:
    if term <= 0.0:
        return float(values[0])
    lower = int(np.floor(term))
    if lower >= last:
        return float(values[last])
    f0 = float(values[lower])
    f1 = float(values[lower + 1])
    return f0 + (f1 - f0) * (term - lower)


def build_contract_paths(
    start_month: int,
    curve_nodes,
    *,
    horizon: int = HORIZON,
    reference_dir: Path | None = None,
) -> dict[str, np.ndarray]:
    """Precompute deterministic policy x month paths for the native recurrence."""
    reference_dir = Path(reference_dir or DEFAULT_REFERENCE_DIR)
    spec = _switches(reference_dir)
    mortality = _load_mortality(reference_dir)
    withdrawals = _load_withdrawals(reference_dir)
    factor_lo, factor_hi, factor_last = _duration_factor_tables(reference_dir)
    curve = np.asarray(curve_nodes, dtype=np.float64)

    names = (
        "mort", "wd", "mva_term", "surr_charge", "lapse_base", "gp_window",
        "redeclare", "anniversary", "inflation", "premium", "market_rate",
        "mva_ref_yield", "lapse_power", "declaration_yield", "mva_lock_yield",
        "mva_factor_lo", "mva_factor_hi", "maturity",
    )
    out = {name: np.zeros(N_POLICIES * horizon, dtype=np.float64) for name in names}
    out["discount_factor"] = np.asarray(
        [curve_df(curve, (t + 1.0) / 12.0) for t in range(horizon)], dtype=np.float64
    )

    initial_sc = (0.09, 0.08, 0.07, 0.06, 0.05)
    renewal_sc = (0.05, 0.04, 0.03, 0.02, 0.01)

    for p in range(N_POLICIES):
        annual = spec["annual_redeclare"][p] > 0.5
        wd_id = str(spec["wd_schedule_id"][p])
        for t in range(horizon):
            j = p * horizon + t
            month = int(start_month) + t
            if month >= POLICY_TERM_MONTHS:
                continue

            age = 60 + month // 12
            if age <= 99:
                q = mortality[(age, "M")]
                out["mort"][j] = 1.0 - (1.0 - q) ** (1.0 / 12.0)
            out["wd"][j] = withdrawals.get((wd_id, month), 0.0)

            gp_index = month // 60 + 1
            if annual and month >= 60:
                mva_term = 0.0
                market_tenor = 1.0
            else:
                mva_term = (60 * gp_index - (month + 1)) / 12.0
                market_tenor = (60 * gp_index - month) / 12.0
            out["mva_term"][j] = mva_term
            out["market_rate"][j] = curve_yield(curve, market_tenor)
            out["mva_ref_yield"][j] = curve_yield(curve, mva_term) if mva_term > 0.0 else 0.0

            if annual:
                window = 1.0 if month == 60 else 0.0
                redeclare = 1.0 if month >= 60 and month % 12 == 0 else 0.0
                declaration_tenor = 1.0
            else:
                window = 1.0 if month > 0 and month % 60 == 0 else 0.0
                redeclare = window
                declaration_tenor = 5.0
            out["gp_window"][j] = window
            out["redeclare"][j] = redeclare
            out["anniversary"][j] = 1.0 if month > 0 and month % 12 == 0 else 0.0
            out["declaration_yield"][j] = curve_yield(curve, declaration_tenor)
            out["mva_lock_yield"][j] = curve_yield(curve, 5.0)

            policy_year = month // 12 + 1
            year_in_period = (month // 12) % 5
            if window:
                sc = 0.0
            elif gp_index <= 1:
                sc = initial_sc[year_in_period]
            elif annual:
                sc = 0.0
            else:
                sc = renewal_sc[year_in_period]
            if age >= 94:
                age_cap = max(0.0, 0.04 - 0.01 * (age - 94))
                sc = min(sc, age_cap)
            out["surr_charge"][j] = sc

            if annual:
                if policy_year <= 5:
                    lapse = 0.01
                elif policy_year == 6:
                    lapse = 0.75
                elif policy_year == 7:
                    lapse = 0.10
                elif policy_year == 8:
                    lapse = 0.075
                else:
                    lapse = 0.03
            else:
                lapse = 0.75 if policy_year > 5 and (policy_year - 1) % 5 == 0 else 0.01
            out["lapse_base"][j] = lapse
            out["lapse_power"][j] = 2.0 if policy_year <= 5 else 2.5
            out["inflation"][j] = 1.025 ** (month // 12)
            if month == 0:
                out["premium"][j] = float(spec["premium"][p])
            out["mva_factor_lo"][j] = _duration_factor(mva_term, factor_lo, factor_last)
            out["mva_factor_hi"][j] = _duration_factor(mva_term, factor_hi, factor_last)
            out["maturity"][j] = 1.0 if month == POLICY_TERM_MONTHS - 1 else 0.0

    return out


def build_ports(
    start_month: int,
    state,
    curve_nodes,
    crediting_spread: float,
    *,
    horizon: int = HORIZON,
    reference_dir: Path | None = None,
) -> dict[str, object]:
    reference_dir = Path(reference_dir or DEFAULT_REFERENCE_DIR)
    spec = _switches(reference_dir)
    paths = build_contract_paths(start_month, curve_nodes, horizon=horizon, reference_dir=reference_dir)
    result: dict[str, object] = {
        "portfolio_state": np.ascontiguousarray(state, dtype=np.float64),
        "crediting_spread": float(crediting_spread),
        "mva_admin_spread": 0.0025,
    }
    for name in (
        "premium", "pols_if_init", "gmir", "mgsv_rate", "mgsv_charge",
        "mgsv_net_wd", "free_rule", "free_rate", "free_exempt", "mva_family",
        "mva_cap", "premium_tax",
    ):
        result[name] = np.ascontiguousarray(spec[name], dtype=np.float64)
    for name, value in paths.items():
        result[name] = np.ascontiguousarray(value, dtype=np.float64)
    return result


