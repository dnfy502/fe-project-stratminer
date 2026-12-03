# Verification Scorecard — t1-deliv_m_c10_exp2-79f2140c9b77

- **Strategy:** deliv_m_c10_exp2
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 10

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.978 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.441 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 30.0% | 1.42 | -34.1% | 3.74 | 286 |
| `statutory` | 27.0% | 1.29 | -34.1% | 3.76 | 288 |
| `base` | 24.9% | 1.22 | -34.1% | 3.73 | 286 |
| `stress` | 20.3% | 1.01 | -34.2% | 3.81 | 293 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 24.9% | 8.0% |
| Sharpe | 1.22 | 0.49 |
| Profit Factor | 2.58 | 1.09 |
| Win Rate | 65.4% | 56.0% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 24.9% | 1.22 | -34.1% |
| `next_close` | 22.0% | 1.09 | -34.0% |
| `t2_open` | 24.2% | 1.16 | -34.0% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 30.8% | 1.14 | -34.1% | 250 |
| 2021 | 19.6% | 1.23 | -8.4% | 248 |
| 2022 | 10.9% | 0.61 | -17.9% | 248 |
| 2023 | 40.1% | 2.43 | -10.4% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 39.7% | 2.16 | -9.3% | 786 |
| bear_sideways | -20.7% | -0.60 | -31.1% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 15/286 trades (sharpe 0.49) |
| execution_delay | PASS | edge survives T+2 execution (96% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.22 vs threshold 0.00 |
| min_trades | PASS | 286 trades vs minimum 30 |
| min_exposure | PASS | exposure 97% / active days 100% vs minimum 55% |
| temporal_stability | PASS | dominant year 2023 carries 38% of gains; 100% of years positive |
| dsr | PASS | DSR 0.978 vs minimum 0.95 |
| pbo | FAIL | PBO 0.441 vs maximum 0.30 |

**Gates passed:** 8/10  •  **Overall:** FAIL
