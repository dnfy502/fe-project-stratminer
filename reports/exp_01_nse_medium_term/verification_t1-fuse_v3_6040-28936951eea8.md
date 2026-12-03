# Verification Scorecard — t1-fuse_v3_6040-28936951eea8

- **Strategy:** fuse_v3_6040
- **Family:** synthesis_ext
- **Rebalance / top-n:** M / 34

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.999 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.431 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 18.1% | 2.15 | -6.9% | 2.90 | 474 |
| `statutory` | 17.2% | 2.05 | -7.3% | 2.89 | 472 |
| `base` | 15.4% | 1.86 | -8.2% | 2.87 | 471 |
| `stress` | 13.4% | 1.63 | -9.4% | 2.84 | 470 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 15.4% | 8.0% |
| Sharpe | 1.86 | 1.03 |
| Profit Factor | 3.47 | 1.21 |
| Win Rate | 71.1% | 44.5% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 15.4% | 1.86 | -8.2% |
| `next_close` | 14.7% | 1.77 | -9.0% |
| `t2_open` | 14.8% | 1.78 | -8.9% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 15.5% | 2.86 | -2.1% | 250 |
| 2021 | 8.0% | 1.07 | -6.3% | 248 |
| 2022 | 4.1% | 0.50 | -6.8% | 248 |
| 2023 | 36.9% | 3.38 | -5.0% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 22.3% | 2.50 | -6.3% | 772 |
| bear_sideways | -6.4% | -0.98 | -7.2% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 24/471 trades (sharpe 1.03) |
| execution_delay | PASS | edge survives T+2 execution (96% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.86 vs threshold 0.00 |
| min_trades | PASS | 471 trades vs minimum 30 |
| dsr | PASS | DSR 0.999 vs minimum 0.95 |
| pbo | FAIL | PBO 0.431 vs maximum 0.30 |

**Gates passed:** 7/8  •  **Overall:** FAIL
