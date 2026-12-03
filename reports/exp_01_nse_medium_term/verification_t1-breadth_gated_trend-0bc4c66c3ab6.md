# Verification Scorecard — t1-breadth_gated_trend-0bc4c66c3ab6

- **Strategy:** breadth_gated_trend
- **Family:** trend_defense
- **Rebalance / top-n:** M / 40

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.830 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.798 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 8.0% | 0.98 | -17.2% | 2.52 | 793 |
| `statutory` | 7.2% | 0.88 | -18.5% | 2.51 | 788 |
| `base` | 5.7% | 0.71 | -20.8% | 2.49 | 798 |
| `stress` | 4.1% | 0.52 | -22.9% | 2.47 | 781 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 5.7% | 0.0% |
| Sharpe | 0.71 | 0.00 |
| Profit Factor | 1.60 | 1.01 |
| Win Rate | 56.6% | 54.4% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 5.7% | 0.71 | -20.8% |
| `next_close` | 4.9% | 0.63 | -21.7% |
| `t2_open` | 5.1% | 0.64 | -21.2% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.0% | 0.00 | 0.0% | 250 |
| 2021 | 20.9% | 1.88 | -9.9% | 248 |
| 2022 | -10.9% | -1.05 | -15.1% | 248 |
| 2023 | 15.9% | 2.07 | -6.0% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 11.2% | 1.29 | -12.3% | 772 |
| bear_sideways | -12.3% | -1.84 | -10.9% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 40/798 trades (sharpe 0.00) |
| execution_delay | PASS | edge survives T+2 execution (90% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 0.71 vs threshold 0.00 |
| min_trades | PASS | 798 trades vs minimum 30 |
| dsr | FAIL | DSR 0.830 vs minimum 0.95 |
| pbo | FAIL | PBO 0.798 vs maximum 0.30 |

**Gates passed:** 5/8  •  **Overall:** FAIL
