# Verification Scorecard — t1-stop_nocap_weekly-e46d100befd1

- **Strategy:** stop_nocap_weekly
- **Family:** portfolio_opt
- **Rebalance / top-n:** W / 40

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.966 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.650 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 15.3% | 1.50 | -14.3% | 2.76 | 2187 |
| `statutory` | 13.9% | 1.38 | -15.1% | 2.74 | 2205 |
| `base` | 12.2% | 1.23 | -15.9% | 2.72 | 2205 |
| `stress` | 10.5% | 1.07 | -16.8% | 2.71 | 2185 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 12.2% | 2.5% |
| Sharpe | 1.23 | 0.07 |
| Profit Factor | 2.60 | 1.30 |
| Win Rate | 68.5% | 66.8% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 12.2% | 1.23 | -15.9% |
| `next_close` | 12.5% | 1.25 | -15.8% |
| `t2_open` | 12.5% | 1.25 | -15.8% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 16.5% | 2.72 | -2.6% | 250 |
| 2021 | 9.9% | 0.92 | -10.2% | 248 |
| 2022 | -2.7% | -0.17 | -13.7% | 248 |
| 2023 | 27.4% | 2.56 | -6.3% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 20.0% | 1.89 | -10.2% | 772 |
| bear_sideways | -12.6% | -1.41 | -12.1% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 111/2205 trades (sharpe 0.07) |
| execution_delay | PASS | edge survives T+2 execution (102% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.23 vs threshold 0.00 |
| min_trades | PASS | 2205 trades vs minimum 30 |
| dsr | PASS | DSR 0.966 vs minimum 0.95 |
| pbo | FAIL | PBO 0.650 vs maximum 0.30 |

**Gates passed:** 6/8  •  **Overall:** FAIL
