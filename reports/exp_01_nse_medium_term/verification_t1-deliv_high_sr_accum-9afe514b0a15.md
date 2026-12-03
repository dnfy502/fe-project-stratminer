# Verification Scorecard — t1-deliv_high_sr_accum-9afe514b0a15

- **Strategy:** deliv_high_sr_accum
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 15

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.843 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.754 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 13.9% | 0.95 | -29.1% | 3.56 | 328 |
| `statutory` | 12.6% | 0.87 | -29.4% | 3.55 | 332 |
| `base` | 10.7% | 0.76 | -30.6% | 3.53 | 332 |
| `stress` | 7.7% | 0.57 | -32.1% | 3.48 | 332 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 10.7% | 1.2% |
| Sharpe | 0.76 | 0.05 |
| Profit Factor | 1.70 | 1.08 |
| Win Rate | 65.1% | 63.2% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 10.7% | 0.76 | -30.6% |
| `next_close` | 12.3% | 0.85 | -28.8% |
| `t2_open` | 13.9% | 0.96 | -26.5% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.0% | 0.00 | 0.0% | 250 |
| 2021 | 33.4% | 1.81 | -12.3% | 248 |
| 2022 | -19.0% | -0.90 | -29.4% | 248 |
| 2023 | 39.6% | 2.62 | -6.0% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 20.9% | 1.39 | -14.9% | 772 |
| bear_sideways | -19.7% | -1.22 | -20.8% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 17/332 trades (sharpe 0.05) |
| execution_delay | PASS | edge survives T+2 execution (128% of next_open sharpe) |
| base_cost_sharpe | PASS | base cost sharpe 0.76 vs threshold 0.00 |
| min_trades | PASS | 332 trades vs minimum 30 |
| dsr | FAIL | DSR 0.843 vs minimum 0.95 |
| pbo | FAIL | PBO 0.754 vs maximum 0.30 |

**Gates passed:** 4/7  •  **Overall:** FAIL
