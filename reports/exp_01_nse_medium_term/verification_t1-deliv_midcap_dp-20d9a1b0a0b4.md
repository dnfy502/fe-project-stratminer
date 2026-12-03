# Verification Scorecard — t1-deliv_midcap_dp-20d9a1b0a0b4

- **Strategy:** deliv_midcap_dp
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 15

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.875 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.542 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 14.0% | 0.98 | -24.7% | 2.96 | 316 |
| `statutory` | 13.9% | 0.98 | -24.3% | 3.01 | 318 |
| `base` | 12.1% | 0.87 | -24.5% | 2.97 | 313 |
| `stress` | 8.9% | 0.66 | -29.5% | 2.92 | 315 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 12.1% | 2.8% |
| Sharpe | 0.87 | 0.26 |
| Profit Factor | 1.93 | 1.05 |
| Win Rate | 63.6% | 41.9% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 12.1% | 0.87 | -24.5% |
| `next_close` | 12.4% | 0.88 | -23.5% |
| `t2_open` | 12.7% | 0.90 | -25.2% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.0% | 0.00 | 0.0% | 250 |
| 2021 | 24.4% | 1.53 | -10.2% | 248 |
| 2022 | -11.2% | -0.48 | -24.4% | 248 |
| 2023 | 43.7% | 2.77 | -10.2% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 20.7% | 1.44 | -14.3% | 772 |
| bear_sideways | -15.2% | -0.91 | -17.8% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 16/313 trades (sharpe 0.26) |
| execution_delay | PASS | edge survives T+2 execution (104% of next_open sharpe) |
| base_cost_sharpe | PASS | base cost sharpe 0.87 vs threshold 0.00 |
| min_trades | PASS | 313 trades vs minimum 30 |
| dsr | FAIL | DSR 0.875 vs minimum 0.95 |
| pbo | FAIL | PBO 0.542 vs maximum 0.30 |

**Gates passed:** 4/7  •  **Overall:** FAIL
