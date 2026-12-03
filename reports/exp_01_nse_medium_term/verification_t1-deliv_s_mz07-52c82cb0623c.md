# Verification Scorecard — t1-deliv_s_mz07-52c82cb0623c

- **Strategy:** deliv_s_mz07
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 12

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.958 |
| Effective trials ($N_{\text{eff}}$) | 4.00 |
| CSCV PBO | 0.617 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 26.8% | 1.61 | -17.5% | 3.23 | 273 |
| `statutory` | 25.9% | 1.57 | -17.7% | 3.23 | 275 |
| `base` | 23.5% | 1.44 | -18.3% | 3.20 | 271 |
| `stress` | 21.0% | 1.31 | -19.0% | 3.17 | 273 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 23.5% | 10.6% |
| Sharpe | 1.44 | 0.73 |
| Profit Factor | 2.97 | 1.15 |
| Win Rate | 68.6% | 42.9% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 23.5% | 1.44 | -18.3% |
| `next_close` | 22.2% | 1.37 | -17.4% |
| `t2_open` | 24.7% | 1.52 | -17.1% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 25.9% | 2.23 | -5.1% | 250 |
| 2021 | 26.0% | 1.46 | -8.3% | 248 |
| 2022 | 9.1% | 0.54 | -18.3% | 248 |
| 2023 | 34.3% | 2.26 | -10.6% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 36.7% | 2.11 | -10.0% | 772 |
| bear_sideways | -15.2% | -1.00 | -19.2% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 14/271 trades (sharpe 0.73) |
| execution_delay | PASS | edge survives T+2 execution (105% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.44 vs threshold 0.00 |
| min_trades | PASS | 271 trades vs minimum 30 |
| dsr | PASS | DSR 0.958 vs minimum 0.95 |
| pbo | FAIL | PBO 0.617 vs maximum 0.30 |

**Gates passed:** 7/8  •  **Overall:** FAIL
