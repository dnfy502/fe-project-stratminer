# Verification Scorecard — t1-deliv_softflow_m12-3fdc784625ee

- **Strategy:** deliv_softflow_m12
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 12

## Verdict: PASS

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.975 |
| Effective trials ($N_{\text{eff}}$) | 3.00 |
| CSCV PBO | 0.234 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 34.4% | 1.61 | -31.8% | 3.53 | 370 |
| `statutory` | 33.0% | 1.56 | -32.2% | 3.54 | 380 |
| `base` | 31.0% | 1.47 | -32.2% | 3.57 | 366 |
| `stress` | 27.0% | 1.30 | -32.2% | 3.57 | 378 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 31.0% | 11.8% |
| Sharpe | 1.47 | 0.67 |
| Profit Factor | 3.20 | 1.13 |
| Win Rate | 58.2% | 55.2% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 31.0% | 1.47 | -32.2% |
| `next_close` | 30.9% | 1.45 | -32.0% |
| `t2_open` | 28.4% | 1.38 | -32.0% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 27.8% | 1.12 | -32.2% | 250 |
| 2021 | 29.4% | 1.42 | -14.0% | 248 |
| 2022 | 17.0% | 0.88 | -16.9% | 248 |
| 2023 | 52.7% | 3.31 | -8.1% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 51.1% | 2.52 | -14.0% | 786 |
| bear_sideways | -24.9% | -0.86 | -30.5% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 19/366 trades (sharpe 0.67) |
| execution_delay | PASS | edge survives T+2 execution (94% of next_open sharpe) |
| base_cost_sharpe | PASS | base cost sharpe 1.47 vs threshold 0.00 |
| min_trades | PASS | 366 trades vs minimum 30 |
| min_exposure | PASS | exposure 96% / active days 100% vs minimum 55% |
| temporal_stability | PASS | dominant year 2023 carries 39% of gains; 100% of years positive |
| dsr | PASS | DSR 0.975 vs minimum 0.95 |
| pbo | PASS | PBO 0.234 vs maximum 0.30 |

**Gates passed:** 9/9  •  **Overall:** PASS
