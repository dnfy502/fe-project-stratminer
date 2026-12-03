# Verification Scorecard — t1-deliv_s_mz08-7e425f14810a

- **Strategy:** deliv_s_mz08
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 12

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.965 |
| Effective trials ($N_{\text{eff}}$) | 3.00 |
| CSCV PBO | 0.588 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 23.3% | 1.50 | -16.9% | 3.19 | 269 |
| `statutory` | 22.5% | 1.46 | -16.8% | 3.19 | 270 |
| `base` | 21.2% | 1.38 | -17.5% | 3.16 | 269 |
| `stress` | 18.7% | 1.24 | -18.1% | 3.15 | 269 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 21.2% | 9.5% |
| Sharpe | 1.38 | 0.70 |
| Profit Factor | 3.04 | 1.14 |
| Win Rate | 65.4% | 43.1% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 21.2% | 1.38 | -17.5% |
| `next_close` | 19.4% | 1.29 | -16.1% |
| `t2_open` | 29.6% | 1.78 | -16.5% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 22.1% | 2.34 | -4.2% | 250 |
| 2021 | 17.0% | 1.11 | -9.1% | 248 |
| 2022 | 11.0% | 0.63 | -17.5% | 248 |
| 2023 | 36.0% | 2.36 | -9.6% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 32.4% | 2.01 | -9.1% | 772 |
| bear_sideways | -12.9% | -0.83 | -17.8% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 14/269 trades (sharpe 0.70) |
| execution_delay | PASS | edge survives T+2 execution (129% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.38 vs threshold 0.00 |
| min_trades | PASS | 269 trades vs minimum 30 |
| dsr | PASS | DSR 0.965 vs minimum 0.95 |
| pbo | FAIL | PBO 0.588 vs maximum 0.30 |

**Gates passed:** 7/8  •  **Overall:** FAIL
