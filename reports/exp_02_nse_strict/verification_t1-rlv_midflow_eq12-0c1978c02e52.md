# Verification Scorecard — t1-rlv_midflow_eq12-0c1978c02e52

- **Strategy:** rlv_midflow_eq12
- **Family:** rel_lowvol
- **Rebalance / top-n:** M / 12

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.969 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.509 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 26.3% | 1.36 | -27.1% | 3.56 | 377 |
| `statutory` | 25.2% | 1.31 | -27.3% | 3.58 | 380 |
| `base` | 21.9% | 1.16 | -27.4% | 3.57 | 381 |
| `stress` | 18.2% | 1.00 | -27.4% | 3.57 | 401 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 21.9% | 4.4% |
| Sharpe | 1.16 | 0.32 |
| Profit Factor | 2.46 | 1.06 |
| Win Rate | 56.2% | 53.2% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 21.9% | 1.16 | -27.4% |
| `next_close` | 21.1% | 1.12 | -27.4% |
| `t2_open` | 20.5% | 1.09 | -27.4% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 28.7% | 1.19 | -27.4% | 250 |
| 2021 | 31.2% | 1.66 | -9.8% | 248 |
| 2022 | 0.5% | 0.13 | -17.7% | 248 |
| 2023 | 29.9% | 2.35 | -7.7% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 35.6% | 2.05 | -9.8% | 786 |
| bear_sideways | -20.0% | -0.67 | -23.9% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 20/381 trades (sharpe 0.32) |
| execution_delay | PASS | edge survives T+2 execution (94% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.16 vs threshold 0.00 |
| min_trades | PASS | 381 trades vs minimum 30 |
| min_exposure | PASS | exposure 97% / active days 100% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 34% of gains; 100% of years positive |
| dsr | PASS | DSR 0.969 vs minimum 0.95 |
| pbo | FAIL | PBO 0.509 vs maximum 0.30 |

**Gates passed:** 8/10  •  **Overall:** FAIL
