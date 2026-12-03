# Verification Scorecard — t1-fuse_recycle-ba82de125807

- **Strategy:** fuse_recycle
- **Family:** synthesis_ext
- **Rebalance / top-n:** M / 34

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.994 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.317 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 19.6% | 1.93 | -9.2% | 3.67 | 478 |
| `statutory` | 18.6% | 1.84 | -9.4% | 3.67 | 485 |
| `base` | 16.1% | 1.62 | -10.2% | 3.64 | 484 |
| `stress` | 13.6% | 1.38 | -11.8% | 3.61 | 488 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 16.1% | 8.1% |
| Sharpe | 1.62 | 0.87 |
| Profit Factor | 3.00 | 1.17 |
| Win Rate | 69.2% | 44.4% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 16.1% | 1.62 | -10.2% |
| `next_close` | 15.3% | 1.54 | -10.9% |
| `t2_open` | 15.3% | 1.54 | -11.1% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 15.4% | 2.64 | -3.2% | 250 |
| 2021 | 12.3% | 1.22 | -7.7% | 248 |
| 2022 | 5.3% | 0.47 | -9.6% | 248 |
| 2023 | 33.6% | 3.35 | -5.0% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 23.9% | 2.29 | -7.7% | 772 |
| bear_sideways | -7.9% | -0.83 | -10.1% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 25/484 trades (sharpe 0.87) |
| execution_delay | PASS | edge survives T+2 execution (95% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.62 vs threshold 0.00 |
| min_trades | PASS | 484 trades vs minimum 30 |
| dsr | PASS | DSR 0.994 vs minimum 0.95 |
| pbo | FAIL | PBO 0.317 vs maximum 0.30 |

**Gates passed:** 7/8  •  **Overall:** FAIL
