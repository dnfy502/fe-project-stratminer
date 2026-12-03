# Verification Scorecard — t1-consist_mom_conc8-5e1ba5287c62

- **Strategy:** consist_mom_conc8
- **Family:** trend_defense
- **Rebalance / top-n:** M / 8

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.774 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.694 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 12.4% | 0.87 | -23.4% | 4.09 | 205 |
| `statutory` | 11.2% | 0.80 | -24.6% | 4.07 | 204 |
| `base` | 8.2% | 0.61 | -27.0% | 4.02 | 204 |
| `stress` | 5.7% | 0.45 | -29.2% | 3.96 | 205 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 8.2% | 0.3% |
| Sharpe | 0.61 | 0.02 |
| Profit Factor | 1.54 | 1.03 |
| Win Rate | 56.9% | 54.4% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 8.2% | 0.61 | -27.0% |
| `next_close` | 8.6% | 0.64 | -24.8% |
| `t2_open` | 5.8% | 0.47 | -27.0% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.0% | 0.00 | 0.0% | 250 |
| 2021 | 25.7% | 1.48 | -14.7% | 248 |
| 2022 | -8.4% | -0.32 | -20.9% | 248 |
| 2023 | 19.4% | 1.48 | -10.0% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 15.6% | 1.11 | -20.7% | 772 |
| bear_sideways | -13.9% | -0.80 | -16.1% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 11/204 trades (sharpe 0.02) |
| execution_delay | PASS | edge survives T+2 execution (77% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 0.61 vs threshold 0.00 |
| min_trades | PASS | 204 trades vs minimum 30 |
| dsr | FAIL | DSR 0.774 vs minimum 0.95 |
| pbo | FAIL | PBO 0.694 vs maximum 0.30 |

**Gates passed:** 5/8  •  **Overall:** FAIL
