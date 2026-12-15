# modelx: pseudo-python
# This file is part of a modelx model.
# It can be imported as a Python module, but functions defined herein
# are model formulas and may not be executable as standard Python.

from modelx.serialize.jsonvalues import *

_formula = lambda policy_id: None

_bases = []

_allow_none = None

_spaces = [
    "Valuation"
]

# ---------------------------------------------------------------------------
# Cells

model_point = lambda: ScenarioInputs.actual_data()[policy_id]["model_point"]

paths = lambda: ScenarioInputs.actual_data()[policy_id]["paths"]

state = lambda: ScenarioInputs.actual_data()[policy_id]["state"]

spread_path = lambda: ScenarioInputs.actual_data()[policy_id]["spread_path"]

def ann_rate(t):
    return 0.01 if paths()['gp_window'][idx(t)] > 0.5 else 0.0


def av(t):
    return av_open(t)


def av_bef_inv(t):
    return av_open(t) - wd_pp(t)


def av_eom(t):
    return av_bef_inv(t) * (1.0 + credit_rate_mth(t))


def av_open(t):
    if t == 0:
        return state_value(0)
    return av_eom(t - 1)


def claims(t):
    death = max(av_eom(t), surr_benefit_pp(t)) * pols_death(t)
    lapse = surr_benefit_pp(t) * pols_lapse(t)
    ann = av_bef_inv(t) * pols_ann(t)
    maturity = max(av_eom(t), mgsv_eom(t)) * pols_maturity(t)
    return death + lapse + ann + maturity


def commission_cf(t):
    return 0.02 * paths()['premium'][idx(t)]


def credit_rate(t):
    if t == 0:
        return state_value(7)
    j = idx(t)
    if paths()['redeclare'][j] > 0.5:
        return max(model_point()['gmir'], paths()['declaration_yield'][j] - spread_path()[t])
    return credit_rate(t - 1)


def credit_rate_mth(t):
    return (1.0 + credit_rate(t)) ** (1.0 / 12.0) - 1.0


def expense_cf(t):
    return 50.0 / 12.0 * paths()['inflation'][idx(t)] * pols_open(t)


def free_wd_avail(t):
    if t == 0:
        return state_value(6)
    j = idx(t)
    if paths()['anniversary'][j] > 0.5:
        if model_point()['free_rule'] < 0.5:
            return model_point()['free_rate'] * av_open(t)
        return interest_ytd_eom(t - 1)
    return free_wd_remain(t - 1)


def free_wd_remain(t):
    return free_wd_avail(t) - wd_free_pp(t)


def idx(t):
    return t


def interest_cum_eom(t):
    return interest_cum_open(t) + interest_month(t)


def interest_cum_open(t):
    if t == 0:
        return state_value(3)
    return interest_cum_eom(t - 1)


def interest_month(t):
    return av_bef_inv(t) * credit_rate_mth(t)


def interest_ytd_eom(t):
    return interest_ytd_open(t) + interest_month(t)


def interest_ytd_open(t):
    if t == 0:
        return state_value(4)
    if paths()['anniversary'][idx(t)] > 0.5:
        return 0.0
    return interest_ytd_eom(t - 1)


def lapse_dyn_market(t):
    cr = credit_rate(t)
    mr = paths()['market_rate'][idx(t)]
    power = paths()['lapse_power'][idx(t)]
    if cr >= mr:
        return -1.25 * (cr - mr) ** power
    if cr >= mr - 0.005:
        return 0.0
    return 1.25 * (mr - 0.005 - cr) ** power


def lapse_dyn_rate(t):
    return lapse_dyn_market(t) * max(0.0, 1.0 - 5.0 * (1.0 - surr_benefit_pp(t) / av_eom(t)))


def lapse_rate(t):
    dyn_factor = 0.35 if mva_in_force(t) else 1.0
    rate = paths()['lapse_base'][idx(t)] * 1.25 + lapse_dyn_rate(t) * dyn_factor
    return min(0.9, max(0.005, rate))


def lapse_rate_mth(t):
    return 1.0 - (1.0 - lapse_rate(t)) ** (1.0 / 12.0)


def liability_pv():
    return -pv(0)


def mgsv_eom(t):
    return (mgsv_open(t) - mgsv_wd_deduct(t) - model_point()['mgsv_charge'] / 12.0) * (1.0 + model_point()['mgsv_rate']) ** (1.0 / 12.0)


def mgsv_open(t):
    if t == 0:
        return state_value(1)
    return mgsv_eom(t - 1)


def mgsv_wd_deduct(t):
    if model_point()['mgsv_net_wd'] > 0.5:
        return wd_payment_pp(t)
    return wd_pp(t)


def mva_amount(t, is_wd):
    if is_wd == 1:
        base = wd_excess_pp(t)
    else:
        base = surr_excess_pp(t)
    raw = mva_rate(t) * base
    rule = model_point()['mva_cap']
    if rule > 3.5:
        return raw
    charge = paths()['surr_charge'][idx(t)] * base
    if rule < 0.5:
        return max(-charge, min(charge, raw))
    if rule < 1.5:
        limit = min(charge, interest_cum_eom(t))
        return max(-limit, min(limit, raw))
    if rule < 2.5:
        return min(charge, raw)
    return max(raw, prem_gmir_eom(t) - av_eom(t))


def mva_in_force(t):
    j = idx(t)
    return paths()['mva_term'][j] > 0.0 and paths()['gp_window'][j] < 0.5


def mva_pp(t):
    return mva_amount(t, 0)


def mva_rate(t):
    if not mva_in_force(t):
        return 0.0
    j = idx(t)
    family = model_point()['mva_family']
    if family < 0.5:
        return (mva_ref_locked(t) - paths()['mva_ref_yield'][j]) * paths()['mva_term'][j]
    if family < 1.5:
        return ((1.0 + mva_ref_locked(t)) / (1.0 + paths()['mva_ref_yield'][j] + mva_admin_spread)) ** paths()['mva_term'][j] - 1.0
    factor = paths()['mva_factor_lo'][j]
    if credit_rate(t) >= 0.06:
        factor = paths()['mva_factor_hi'][j]
    return (credit_rate(t) - paths()['market_rate'][j]) * factor


def mva_ref_locked(t):
    if t == 0:
        return state_value(8)
    j = idx(t)
    if paths()['redeclare'][j] > 0.5:
        return paths()['mva_lock_yield'][j]
    return mva_ref_locked(t - 1)


def net_cf(t):
    return paths()['premium'][idx(t)] - withdrawal_cf(t) - claims(t) - commission_cf(t) - premium_tax_cf(t) - expense_cf(t)


def policy_state(t):
    return np.array([
        av_open(t), mgsv_open(t), pols_open(t), interest_cum_open(t),
        interest_ytd_open(t), prem_gmir_open(t), free_wd_avail(t),
        credit_rate(t), mva_ref_locked(t),
    ], dtype=float)


def pols_after_ann(t):
    return pols_open(t) * (1.0 - ann_rate(t))


def pols_after_lapse(t):
    return pols_after_mort(t) * (1.0 - lapse_rate_mth(t))


def pols_after_mort(t):
    return pols_after_ann(t) * (1.0 - paths()['mort'][idx(t)])


def pols_ann(t):
    return pols_open(t) * ann_rate(t)


def pols_death(t):
    return pols_after_ann(t) * paths()['mort'][idx(t)]


def pols_eom(t):
    return pols_after_lapse(t) * (1.0 - paths()['maturity'][idx(t)])


def pols_lapse(t):
    return pols_after_mort(t) * lapse_rate_mth(t)


def pols_maturity(t):
    return pols_after_lapse(t) * paths()['maturity'][idx(t)]


def pols_open(t):
    if t == 0:
        return state_value(2)
    return pols_eom(t - 1)


def prem_gmir_eom(t):
    return (prem_gmir_open(t) - wd_pp(t)) * (1.0 + model_point()['gmir']) ** (1.0 / 12.0)


def prem_gmir_open(t):
    if t == 0:
        return state_value(5)
    return prem_gmir_eom(t - 1)


def premium_tax_cf(t):
    return model_point()['premium_tax'] * paths()['premium'][idx(t)]


def pv(t):
    if t >= HORIZON:
        return 0.0
    return net_cf(t) * paths()['discount_factor'][t] + pv(t + 1)


def state_value(k):
    return state()[k]


def surr_benefit_pp(t):
    return max(surr_value_pp(t), mgsv_eom(t))


def surr_charge_pp(t):
    return paths()['surr_charge'][idx(t)] * surr_excess_pp(t)


def surr_excess_pp(t):
    if model_point()['free_exempt'] > 0.5:
        return max(0.0, av_eom(t) - free_wd_remain(t))
    return av_eom(t)


def surr_value_pp(t):
    return av_eom(t) + mva_pp(t) - surr_charge_pp(t)


def wd_charge_pp(t):
    return paths()['surr_charge'][idx(t)] * wd_excess_pp(t)


def wd_excess_pp(t):
    if model_point()['free_exempt'] > 0.5:
        return max(0.0, wd_pp(t) - free_wd_avail(t))
    return wd_pp(t)


def wd_free_pp(t):
    return min(wd_pp(t), free_wd_avail(t))


def wd_mva_pp(t):
    return mva_amount(t, 1)


def wd_payment_pp(t):
    return wd_pp(t) + wd_mva_pp(t) - wd_charge_pp(t)


def wd_pp(t):
    return paths()['wd'][idx(t)]


def withdrawal_cf(t):
    return wd_payment_pp(t) * pols_open(t)


def results():
    """Everything one policy hands over: its own cashflows and its valuations."""
    return {
        # (36,) actual net cashflow by month
        'net_cf': np.array([net_cf(t) for t in projection_months]),
        # (3, 8) liability PV by valuation month and by base or key rate
        'liability_pv': np.array([[Valuation[m, k].liability_pv() for k in shocks]
                                  for m in snapshot_months]),
        # (3, 480) net cashflow of the base valuation by valuation month
        'base_net_cf': np.array([[Valuation[m, -1].net_cf(t) for t in inner_months]
                                 for m in snapshot_months]),
    }


# ---------------------------------------------------------------------------
# References

projection_months = ("Pickle", 6)

snapshot_months = ("Pickle", 7)

shocks = ("Pickle", 8)

inner_months = ("Pickle", 9)

HORIZON = 36

np = ("Module", "numpy")

mva_admin_spread = 0.0025

ScenarioInputs = ("Interface", ("..", "ScenarioInputs"), "auto")