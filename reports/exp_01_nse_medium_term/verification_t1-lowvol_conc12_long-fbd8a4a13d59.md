# Verification Scorecard — t1-lowvol_conc12_long-fbd8a4a13d59

- **Strategy:** lowvol_conc12_long
- **Family:** trend_defense
- **Rebalance / top-n:** M / 12

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.924 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.702 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 18.0% | 1.27 | -23.0% | 3.11 | 289 |
| `statutory` | 17.2% | 1.22 | -24.8% | 3.15 | 284 |
| `base` | 13.3% | 0.98 | -26.5% | 3.09 | 286 |
| `stress` | 12.6% | 0.93 | -27.0% | 3.11 | 287 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 13.3% | 3.4% |
| Sharpe | 0.98 | 0.10 |
| Profit Factor | 1.98 | 1.24 |
| Win Rate | 67.8% | 66.1% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 13.3% | 0.98 | -26.5% |
| `next_close` | 15.4% | 1.11 | -25.0% |
| `t2_open` | 14.7% | 1.06 | -25.7% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 10.7% | 0.83 | -8.0% | 250 |
| 2021 | 36.9% | 2.11 | -12.0% | 248 |
| 2022 | -6.8% | -0.36 | -22.3% | 248 |
| 2023 | 16.8% | 1.69 | -6.3% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 21.9% | 1.46 | -15.5% | 772 |
| bear_sideways | -12.3% | -1.04 | -15.9% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 15/286 trades (sharpe 0.10) |
| execution_delay | PASS | edge survives T+2 execution (108% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 0.98 vs threshold 0.00 |
| min_trades | PASS | 286 trades vs minimum 30 |
| dsr | FAIL | DSR 0.924 vs minimum 0.95 |
| pbo | FAIL | PBO 0.702 vs maximum 0.30 |

**Gates passed:** 5/8  •  **Overall:** FAIL
