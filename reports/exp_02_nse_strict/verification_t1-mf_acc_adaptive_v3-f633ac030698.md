# Verification Scorecard — t1-mf_acc_adaptive_v3-f633ac030698

- **Strategy:** mf_acc_adaptive_v3
- **Family:** multi_factor
- **Rebalance / top-n:** M / 14

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.997 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.548 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 24.7% | 1.81 | -16.3% | 3.14 | 325 |
| `statutory` | 23.8% | 1.75 | -16.9% | 3.14 | 318 |
| `base` | 21.6% | 1.60 | -18.2% | 3.12 | 317 |
| `stress` | 19.0% | 1.43 | -19.5% | 3.06 | 326 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 21.6% | 9.2% |
| Sharpe | 1.60 | 0.76 |
| Profit Factor | 2.97 | 1.15 |
| Win Rate | 52.4% | 45.2% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 21.6% | 1.60 | -18.2% |
| `next_close` | 21.8% | 1.62 | -15.8% |
| `t2_open` | 22.3% | 1.64 | -21.3% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 20.1% | 2.31 | -4.1% | 250 |
| 2021 | 35.0% | 2.11 | -10.8% | 248 |
| 2022 | 2.7% | 0.25 | -16.7% | 248 |
| 2023 | 31.5% | 2.68 | -7.3% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 30.1% | 2.12 | -12.0% | 786 |
| bear_sideways | -7.4% | -0.56 | -11.6% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 16/317 trades (sharpe 0.76) |
| execution_delay | PASS | edge survives T+2 execution (103% of next_open sharpe) |
| base_cost_sharpe | PASS | base cost sharpe 1.60 vs threshold 0.00 |
| min_trades | PASS | 317 trades vs minimum 30 |
| min_exposure | PASS | exposure 78% / active days 81% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 38% of gains; 100% of years positive |
| dsr | PASS | DSR 0.997 vs minimum 0.95 |
| pbo | FAIL | PBO 0.548 vs maximum 0.30 |

**Gates passed:** 8/9  •  **Overall:** FAIL
