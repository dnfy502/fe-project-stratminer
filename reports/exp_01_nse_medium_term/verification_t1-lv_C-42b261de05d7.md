# Verification Scorecard — t1-lv_C-42b261de05d7

- **Strategy:** lv_C
- **Family:** portfolio_opt
- **Rebalance / top-n:** M / 20

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.944 |
| Effective trials ($N_{\text{eff}}$) | 3.00 |
| CSCV PBO | 0.599 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 6.0% | 1.64 | -4.4% | 1.95 | 178 |
| `statutory` | 5.4% | 1.51 | -4.7% | 1.93 | 178 |
| `base` | 4.5% | 1.24 | -5.6% | 1.92 | 181 |
| `stress` | 3.5% | 0.95 | -6.6% | 1.91 | 179 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 4.5% | 2.7% |
| Sharpe | 1.24 | 0.78 |
| Profit Factor | 2.66 | 1.30 |
| Win Rate | 63.5% | 12.0% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 4.5% | 1.24 | -5.6% |
| `next_close` | 4.7% | 1.26 | -4.6% |
| `t2_open` | 4.5% | 1.25 | -5.2% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.0% | 0.00 | 0.0% | 250 |
| 2021 | 6.8% | 2.25 | -1.0% | 248 |
| 2022 | -3.7% | -1.32 | -4.5% | 248 |
| 2023 | 16.1% | 2.54 | -2.5% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 5.7% | 1.45 | -4.7% | 772 |
| bear_sideways | -0.1% | -0.04 | -2.0% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 10/181 trades (sharpe 0.78) |
| execution_delay | PASS | edge survives T+2 execution (101% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.24 vs threshold 0.00 |
| min_trades | PASS | 181 trades vs minimum 30 |
| dsr | FAIL | DSR 0.944 vs minimum 0.95 |
| pbo | FAIL | PBO 0.599 vs maximum 0.30 |

**Gates passed:** 6/8  •  **Overall:** FAIL
