# Verification Scorecard — t1-deliv_trend_m14-cdc05e67a712

- **Strategy:** deliv_trend_m14
- **Family:** delivery_flow_defensive
- **Rebalance / top-n:** M / 14

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.966 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.535 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 24.9% | 1.45 | -23.9% | 5.15 | 512 |
| `statutory` | 23.4% | 1.38 | -24.6% | 5.15 | 503 |
| `base` | 18.7% | 1.14 | -26.3% | 5.18 | 511 |
| `stress` | 14.0% | 0.89 | -28.0% | 5.19 | 507 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 18.7% | 3.7% |
| Sharpe | 1.14 | 0.31 |
| Profit Factor | 1.85 | 1.06 |
| Win Rate | 54.0% | 56.0% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 18.7% | 1.14 | -26.3% |
| `next_close` | 18.1% | 1.10 | -25.2% |
| `t2_open` | 19.0% | 1.15 | -24.8% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 32.5% | 1.58 | -23.3% | 250 |
| 2021 | 19.2% | 1.12 | -15.3% | 248 |
| 2022 | -3.8% | -0.14 | -20.1% | 248 |
| 2023 | 30.7% | 2.61 | -7.8% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 29.5% | 1.84 | -15.3% | 786 |
| bear_sideways | -15.4% | -0.67 | -21.4% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 26/511 trades (sharpe 0.31) |
| execution_delay | PASS | edge survives T+2 execution (101% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.14 vs threshold 0.00 |
| min_trades | PASS | 511 trades vs minimum 30 |
| min_exposure | PASS | exposure 84% / active days 100% vs minimum 55% |
| temporal_stability | PASS | dominant year 2020 carries 39% of gains; 75% of years positive |
| dsr | PASS | DSR 0.966 vs minimum 0.95 |
| pbo | FAIL | PBO 0.535 vs maximum 0.30 |

**Gates passed:** 8/10  •  **Overall:** FAIL
