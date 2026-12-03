# Verification Scorecard — t1-lowvol_compounder_v3-7b6c20bb6504

- **Strategy:** lowvol_compounder_v3
- **Family:** trend_defense
- **Rebalance / top-n:** M / 30

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.752 |
| Effective trials ($N_{\text{eff}}$) | 3.00 |
| CSCV PBO | 0.770 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 12.5% | 1.14 | -23.3% | 3.96 | 693 |
| `statutory` | 11.9% | 1.09 | -23.3% | 3.92 | 691 |
| `base` | 9.2% | 0.86 | -25.8% | 3.87 | 692 |
| `stress` | 6.3% | 0.62 | -27.9% | 3.84 | 696 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 9.2% | 1.2% |
| Sharpe | 0.86 | 0.05 |
| Profit Factor | 1.66 | 1.08 |
| Win Rate | 61.7% | 59.7% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 9.2% | 0.86 | -25.8% |
| `next_close` | 9.6% | 0.90 | -23.7% |
| `t2_open` | 9.5% | 0.89 | -22.4% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.0% | 0.00 | 0.0% | 250 |
| 2021 | 21.1% | 1.61 | -14.6% | 248 |
| 2022 | -4.7% | -0.24 | -19.1% | 248 |
| 2023 | 23.5% | 2.25 | -6.2% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 16.4% | 1.52 | -16.9% | 772 |
| bear_sideways | -14.3% | -1.18 | -15.1% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 35/692 trades (sharpe 0.05) |
| execution_delay | PASS | edge survives T+2 execution (103% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 0.86 vs threshold 0.00 |
| min_trades | PASS | 692 trades vs minimum 30 |
| dsr | FAIL | DSR 0.752 vs minimum 0.95 |
| pbo | FAIL | PBO 0.770 vs maximum 0.30 |

**Gates passed:** 5/8  •  **Overall:** FAIL
