# Verification Scorecard — t1-deliv_s_mz10-0aca58df15e5

- **Strategy:** deliv_s_mz10
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 12

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.948 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.538 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 19.6% | 1.31 | -21.2% | 3.23 | 265 |
| `statutory` | 18.8% | 1.26 | -22.0% | 3.21 | 264 |
| `base` | 16.4% | 1.12 | -23.5% | 3.21 | 268 |
| `stress` | 13.9% | 0.97 | -25.3% | 3.18 | 268 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 16.4% | 4.8% |
| Sharpe | 1.12 | 0.40 |
| Profit Factor | 2.32 | 1.08 |
| Win Rate | 63.1% | 42.4% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 16.4% | 1.12 | -23.5% |
| `next_close` | 16.1% | 1.11 | -21.7% |
| `t2_open` | 26.6% | 1.68 | -16.6% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 15.9% | 2.03 | -4.4% | 250 |
| 2021 | 14.8% | 0.96 | -15.0% | 248 |
| 2022 | 4.7% | 0.34 | -19.7% | 248 |
| 2023 | 31.8% | 2.19 | -10.8% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 27.0% | 1.74 | -15.0% | 772 |
| bear_sideways | -15.6% | -1.04 | -19.5% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 14/268 trades (sharpe 0.40) |
| execution_delay | PASS | edge survives T+2 execution (151% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.12 vs threshold 0.00 |
| min_trades | PASS | 268 trades vs minimum 30 |
| dsr | FAIL | DSR 0.948 vs minimum 0.95 |
| pbo | FAIL | PBO 0.538 vs maximum 0.30 |

**Gates passed:** 5/8  •  **Overall:** FAIL
