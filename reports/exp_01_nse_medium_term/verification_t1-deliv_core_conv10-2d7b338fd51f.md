# Verification Scorecard — t1-deliv_core_conv10-2d7b338fd51f

- **Strategy:** deliv_core_conv10
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 10

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.958 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.636 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 20.2% | 1.42 | -16.7% | 4.78 | 262 |
| `statutory` | 18.9% | 1.35 | -17.1% | 4.75 | 260 |
| `base` | 16.0% | 1.16 | -18.1% | 4.71 | 266 |
| `stress` | 12.8% | 0.95 | -19.9% | 4.66 | 264 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 16.0% | 6.4% |
| Sharpe | 1.16 | 0.25 |
| Profit Factor | 2.12 | 1.39 |
| Win Rate | 63.5% | 61.5% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 16.0% | 1.16 | -18.1% |
| `next_close` | 15.1% | 1.10 | -20.1% |
| `t2_open` | 16.8% | 1.21 | -19.1% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.0% | 0.00 | 0.0% | 250 |
| 2021 | 21.7% | 1.35 | -15.2% | 248 |
| 2022 | 6.7% | 0.43 | -14.5% | 248 |
| 2023 | 39.7% | 3.01 | -5.4% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 25.1% | 1.76 | -15.2% | 772 |
| bear_sideways | -12.7% | -0.86 | -15.3% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 14/266 trades (sharpe 0.25) |
| execution_delay | PASS | edge survives T+2 execution (105% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.16 vs threshold 0.00 |
| min_trades | PASS | 266 trades vs minimum 30 |
| dsr | PASS | DSR 0.958 vs minimum 0.95 |
| pbo | FAIL | PBO 0.636 vs maximum 0.30 |

**Gates passed:** 6/8  •  **Overall:** FAIL
