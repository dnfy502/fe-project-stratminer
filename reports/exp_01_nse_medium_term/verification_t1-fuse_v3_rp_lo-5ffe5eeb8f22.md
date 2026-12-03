# Verification Scorecard — t1-fuse_v3_rp_lo-5ffe5eeb8f22

- **Strategy:** fuse_v3_rp_lo
- **Family:** synthesis_ext
- **Rebalance / top-n:** M / 34

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 1.000 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.317 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 19.3% | 2.55 | -8.0% | 2.77 | 477 |
| `statutory` | 18.6% | 2.45 | -8.1% | 2.76 | 480 |
| `base` | 16.8% | 2.24 | -8.6% | 2.75 | 479 |
| `stress` | 15.0% | 2.00 | -9.7% | 2.72 | 486 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 16.8% | 9.5% |
| Sharpe | 2.24 | 1.34 |
| Profit Factor | 4.08 | 1.29 |
| Win Rate | 72.9% | 43.2% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 16.8% | 2.24 | -8.6% |
| `next_close` | 16.4% | 2.19 | -9.0% |
| `t2_open` | 16.6% | 2.21 | -8.8% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 14.4% | 3.13 | -1.5% | 250 |
| 2021 | 18.8% | 2.64 | -5.5% | 248 |
| 2022 | 0.8% | 0.14 | -6.3% | 248 |
| 2023 | 36.2% | 3.47 | -5.0% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 24.3% | 2.92 | -7.0% | 772 |
| bear_sideways | -6.4% | -1.40 | -7.2% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 24/479 trades (sharpe 1.34) |
| execution_delay | PASS | edge survives T+2 execution (99% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 2.24 vs threshold 0.00 |
| min_trades | PASS | 479 trades vs minimum 30 |
| dsr | PASS | DSR 1.000 vs minimum 0.95 |
| pbo | FAIL | PBO 0.317 vs maximum 0.30 |

**Gates passed:** 7/8  •  **Overall:** FAIL
