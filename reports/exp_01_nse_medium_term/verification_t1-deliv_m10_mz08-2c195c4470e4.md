# Verification Scorecard — t1-deliv_m10_mz08-2c195c4470e4

- **Strategy:** deliv_m10_mz08
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 10

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.988 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.551 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 25.9% | 1.62 | -15.9% | 3.17 | 220 |
| `statutory` | 25.0% | 1.58 | -16.1% | 3.16 | 222 |
| `base` | 22.8% | 1.46 | -16.5% | 3.14 | 222 |
| `stress` | 20.4% | 1.32 | -17.0% | 3.13 | 223 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 22.8% | 10.5% |
| Sharpe | 1.46 | 0.75 |
| Profit Factor | 3.27 | 1.15 |
| Win Rate | 66.7% | 44.0% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 22.8% | 1.46 | -16.5% |
| `next_close` | 21.2% | 1.38 | -15.4% |
| `t2_open` | 27.8% | 1.65 | -17.1% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 22.0% | 2.29 | -4.7% | 250 |
| 2021 | 17.9% | 1.15 | -10.1% | 248 |
| 2022 | 12.9% | 0.73 | -16.5% | 248 |
| 2023 | 40.1% | 2.45 | -10.5% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 34.0% | 2.07 | -10.1% | 772 |
| bear_sideways | -11.3% | -0.71 | -17.3% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 12/222 trades (sharpe 0.75) |
| execution_delay | PASS | edge survives T+2 execution (113% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.46 vs threshold 0.00 |
| min_trades | PASS | 222 trades vs minimum 30 |
| dsr | PASS | DSR 0.988 vs minimum 0.95 |
| pbo | FAIL | PBO 0.551 vs maximum 0.30 |

**Gates passed:** 7/8  •  **Overall:** FAIL
