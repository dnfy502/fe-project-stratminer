# Verification Scorecard — t1-deliv_m_c10-4bda407a1ad4

- **Strategy:** deliv_m_c10
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 10

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.995 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.547 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 31.6% | 1.80 | -17.5% | 3.25 | 233 |
| `statutory` | 30.7% | 1.75 | -17.6% | 3.25 | 233 |
| `base` | 28.2% | 1.63 | -18.1% | 3.24 | 234 |
| `stress` | 25.5% | 1.50 | -18.6% | 3.21 | 232 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 28.2% | 14.2% |
| Sharpe | 1.63 | 0.91 |
| Profit Factor | 3.65 | 1.19 |
| Win Rate | 70.9% | 43.3% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 28.2% | 1.63 | -18.1% |
| `next_close` | 27.0% | 1.57 | -17.2% |
| `t2_open` | 30.6% | 1.73 | -15.9% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 27.9% | 2.34 | -5.0% | 250 |
| 2021 | 36.7% | 1.93 | -7.2% | 248 |
| 2022 | 8.6% | 0.51 | -18.1% | 248 |
| 2023 | 42.5% | 2.54 | -10.5% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 43.8% | 2.36 | -9.6% | 772 |
| bear_sideways | -15.9% | -0.99 | -19.0% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 12/234 trades (sharpe 0.91) |
| execution_delay | PASS | edge survives T+2 execution (106% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.63 vs threshold 0.00 |
| min_trades | PASS | 234 trades vs minimum 30 |
| dsr | PASS | DSR 0.995 vs minimum 0.95 |
| pbo | FAIL | PBO 0.547 vs maximum 0.30 |

**Gates passed:** 7/8  •  **Overall:** FAIL
