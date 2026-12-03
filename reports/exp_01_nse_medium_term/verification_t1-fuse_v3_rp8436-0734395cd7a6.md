# Verification Scorecard — t1-fuse_v3_rp8436-0734395cd7a6

- **Strategy:** fuse_v3_rp8436
- **Family:** synthesis_ext
- **Rebalance / top-n:** M / 34

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.999 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.403 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 18.1% | 2.22 | -7.4% | 3.08 | 486 |
| `statutory` | 17.4% | 2.15 | -7.3% | 3.06 | 485 |
| `base` | 15.5% | 1.93 | -8.2% | 3.04 | 483 |
| `stress` | 13.6% | 1.71 | -9.0% | 3.01 | 491 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 15.5% | 8.7% |
| Sharpe | 1.93 | 1.14 |
| Profit Factor | 3.45 | 1.24 |
| Win Rate | 68.1% | 44.4% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 15.5% | 1.93 | -8.2% |
| `next_close` | 15.1% | 1.87 | -8.0% |
| `t2_open` | 15.3% | 1.90 | -7.9% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 16.1% | 3.01 | -1.9% | 250 |
| 2021 | 9.3% | 1.28 | -5.9% | 248 |
| 2022 | 4.0% | 0.49 | -6.2% | 248 |
| 2023 | 35.3% | 3.38 | -5.1% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 22.2% | 2.55 | -6.9% | 772 |
| bear_sideways | -5.6% | -0.93 | -6.7% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 25/483 trades (sharpe 1.14) |
| execution_delay | PASS | edge survives T+2 execution (98% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.93 vs threshold 0.00 |
| min_trades | PASS | 483 trades vs minimum 30 |
| dsr | PASS | DSR 0.999 vs minimum 0.95 |
| pbo | FAIL | PBO 0.403 vs maximum 0.30 |

**Gates passed:** 7/8  •  **Overall:** FAIL
