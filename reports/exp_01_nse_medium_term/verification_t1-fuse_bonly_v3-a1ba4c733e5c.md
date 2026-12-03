# Verification Scorecard — t1-fuse_bonly_v3-a1ba4c733e5c

- **Strategy:** fuse_bonly_v3
- **Family:** synthesis_ext
- **Rebalance / top-n:** M / 12

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.979 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.431 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 25.3% | 1.53 | -18.6% | 3.65 | 227 |
| `statutory` | 24.3% | 1.48 | -19.2% | 3.64 | 228 |
| `base` | 21.6% | 1.34 | -21.0% | 3.59 | 232 |
| `stress` | 18.8% | 1.20 | -22.3% | 3.57 | 236 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 21.6% | 9.8% |
| Sharpe | 1.34 | 0.69 |
| Profit Factor | 2.96 | 1.14 |
| Win Rate | 66.4% | 44.0% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 21.6% | 1.34 | -21.0% |
| `next_close` | 20.6% | 1.29 | -20.8% |
| `t2_open` | 21.3% | 1.33 | -20.0% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 28.6% | 2.39 | -5.2% | 250 |
| 2021 | 5.6% | 0.43 | -15.7% | 248 |
| 2022 | 7.8% | 0.47 | -16.3% | 248 |
| 2023 | 49.3% | 2.97 | -6.7% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 33.3% | 1.95 | -16.1% | 772 |
| bear_sideways | -12.7% | -0.78 | -17.0% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 12/232 trades (sharpe 0.69) |
| execution_delay | PASS | edge survives T+2 execution (99% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.34 vs threshold 0.00 |
| min_trades | PASS | 232 trades vs minimum 30 |
| dsr | PASS | DSR 0.979 vs minimum 0.95 |
| pbo | FAIL | PBO 0.431 vs maximum 0.30 |

**Gates passed:** 7/8  •  **Overall:** FAIL
