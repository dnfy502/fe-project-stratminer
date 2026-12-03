# Verification Scorecard — t1-er_smooth_uptrend-867bcd62304f

- **Strategy:** er_smooth_uptrend
- **Family:** trend_defense
- **Rebalance / top-n:** M / 20

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.969 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.763 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 18.8% | 1.32 | -19.0% | 4.32 | 524 |
| `statutory` | 17.2% | 1.23 | -19.3% | 4.26 | 523 |
| `base` | 14.1% | 1.03 | -22.1% | 4.25 | 522 |
| `stress` | 10.9% | 0.81 | -24.9% | 4.18 | 522 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 14.1% | 4.2% |
| Sharpe | 1.03 | 0.13 |
| Profit Factor | 1.81 | 1.21 |
| Win Rate | 58.6% | 56.4% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 14.1% | 1.03 | -22.1% |
| `next_close` | 15.4% | 1.11 | -21.2% |
| `t2_open` | 15.1% | 1.09 | -19.0% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | -0.0% | 0.02 | -5.2% | 250 |
| 2021 | 35.0% | 1.87 | -10.7% | 248 |
| 2022 | 2.4% | 0.22 | -18.8% | 248 |
| 2023 | 22.9% | 1.91 | -9.1% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 23.7% | 1.64 | -14.2% | 772 |
| bear_sideways | -15.3% | -1.07 | -18.9% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 27/522 trades (sharpe 0.13) |
| execution_delay | PASS | edge survives T+2 execution (106% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.03 vs threshold 0.00 |
| min_trades | PASS | 522 trades vs minimum 30 |
| dsr | PASS | DSR 0.969 vs minimum 0.95 |
| pbo | FAIL | PBO 0.763 vs maximum 0.30 |

**Gates passed:** 6/8  •  **Overall:** FAIL
