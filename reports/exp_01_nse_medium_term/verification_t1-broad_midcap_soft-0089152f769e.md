# Verification Scorecard — t1-broad_midcap_soft-0089152f769e

- **Strategy:** broad_midcap_soft
- **Family:** trend_defense
- **Rebalance / top-n:** M / 40

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.944 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.836 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 24.1% | 1.37 | -24.0% | 4.62 | 976 |
| `statutory` | 23.4% | 1.34 | -24.2% | 4.57 | 970 |
| `base` | 18.8% | 1.10 | -25.0% | 4.53 | 976 |
| `stress` | 13.7% | 0.84 | -26.6% | 4.45 | 983 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 18.8% | 4.2% |
| Sharpe | 1.10 | 0.10 |
| Profit Factor | 1.79 | 1.15 |
| Win Rate | 63.9% | 62.0% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 18.8% | 1.10 | -25.0% |
| `next_close` | 21.0% | 1.22 | -23.2% |
| `t2_open` | 24.2% | 1.36 | -21.8% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.0% | 0.00 | 0.0% | 250 |
| 2021 | 48.7% | 2.24 | -9.2% | 248 |
| 2022 | -3.7% | -0.04 | -25.0% | 248 |
| 2023 | 39.4% | 2.16 | -14.7% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 32.4% | 1.83 | -17.5% | 772 |
| bear_sideways | -19.7% | -1.02 | -25.7% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 49/976 trades (sharpe 0.10) |
| execution_delay | PASS | edge survives T+2 execution (123% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.10 vs threshold 0.00 |
| min_trades | PASS | 976 trades vs minimum 30 |
| dsr | FAIL | DSR 0.944 vs minimum 0.95 |
| pbo | FAIL | PBO 0.836 vs maximum 0.30 |

**Gates passed:** 5/8  •  **Overall:** FAIL
