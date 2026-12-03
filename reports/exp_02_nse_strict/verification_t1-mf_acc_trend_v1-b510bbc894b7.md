# Verification Scorecard — t1-mf_acc_trend_v1-b510bbc894b7

- **Strategy:** mf_acc_trend_v1
- **Family:** multi_factor
- **Rebalance / top-n:** M / 14

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.998 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.502 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 27.0% | 1.80 | -20.6% | 2.13 | 314 |
| `statutory` | 26.4% | 1.77 | -21.1% | 2.13 | 322 |
| `base` | 24.7% | 1.67 | -22.0% | 2.14 | 316 |
| `stress` | 22.9% | 1.55 | -23.2% | 2.13 | 336 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 24.7% | 9.6% |
| Sharpe | 1.67 | 0.74 |
| Profit Factor | 3.68 | 1.15 |
| Win Rate | 54.1% | 44.8% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 24.7% | 1.67 | -22.0% |
| `next_close` | 24.1% | 1.64 | -20.7% |
| `t2_open` | 24.4% | 1.65 | -20.4% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 18.1% | 1.88 | -4.8% | 250 |
| 2021 | 55.6% | 2.96 | -10.4% | 248 |
| 2022 | 0.2% | 0.10 | -20.5% | 248 |
| 2023 | 31.5% | 2.42 | -9.6% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 36.1% | 2.30 | -13.7% | 786 |
| bear_sideways | -12.5% | -0.91 | -16.2% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 16/316 trades (sharpe 0.74) |
| execution_delay | PASS | edge survives T+2 execution (99% of next_open sharpe) |
| base_cost_sharpe | PASS | base cost sharpe 1.67 vs threshold 0.00 |
| min_trades | PASS | 316 trades vs minimum 30 |
| min_exposure | PASS | exposure 78% / active days 81% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 50% of gains; 100% of years positive |
| dsr | PASS | DSR 0.998 vs minimum 0.95 |
| pbo | FAIL | PBO 0.502 vs maximum 0.30 |

**Gates passed:** 8/9  •  **Overall:** FAIL
