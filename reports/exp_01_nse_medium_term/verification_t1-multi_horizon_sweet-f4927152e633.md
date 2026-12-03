# Verification Scorecard — t1-multi_horizon_sweet-f4927152e633

- **Strategy:** multi_horizon_sweet
- **Family:** trend_defense
- **Rebalance / top-n:** M / 25

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.740 |
| Effective trials ($N_{\text{eff}}$) | 3.00 |
| CSCV PBO | 0.749 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 15.1% | 1.07 | -29.3% | 4.11 | 583 |
| `statutory` | 14.1% | 1.01 | -29.5% | 4.07 | 586 |
| `base` | 11.0% | 0.82 | -30.2% | 4.05 | 587 |
| `stress` | 7.6% | 0.59 | -33.7% | 3.98 | 584 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 11.0% | -0.0% |
| Sharpe | 0.82 | 0.00 |
| Profit Factor | 1.63 | 1.00 |
| Win Rate | 65.1% | 63.2% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 11.0% | 0.82 | -30.2% |
| `next_close` | 11.1% | 0.82 | -29.6% |
| `t2_open` | 11.7% | 0.86 | -28.1% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.0% | 0.00 | 0.0% | 250 |
| 2021 | 31.4% | 1.74 | -13.0% | 248 |
| 2022 | -11.5% | -0.53 | -25.6% | 248 |
| 2023 | 31.0% | 2.37 | -7.9% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 21.5% | 1.51 | -18.6% | 772 |
| bear_sideways | -20.5% | -1.41 | -20.7% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 30/587 trades (sharpe 0.00) |
| execution_delay | PASS | edge survives T+2 execution (105% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 0.82 vs threshold 0.00 |
| min_trades | PASS | 587 trades vs minimum 30 |
| dsr | FAIL | DSR 0.740 vs minimum 0.95 |
| pbo | FAIL | PBO 0.749 vs maximum 0.30 |

**Gates passed:** 5/8  •  **Overall:** FAIL
