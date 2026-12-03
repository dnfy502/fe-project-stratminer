# Verification Scorecard — t1-mf_acc_h90_n16-7d514d8a869f

- **Strategy:** mf_acc_h90_n16
- **Family:** multi_factor
- **Rebalance / top-n:** M / 16

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.997 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.666 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 24.2% | 1.75 | -21.4% | 2.12 | 313 |
| `statutory` | 23.6% | 1.72 | -21.6% | 2.13 | 314 |
| `base` | 22.0% | 1.60 | -22.7% | 2.13 | 335 |
| `stress` | 20.3% | 1.49 | -23.7% | 2.12 | 333 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 22.0% | 8.4% |
| Sharpe | 1.60 | 0.69 |
| Profit Factor | 3.15 | 1.14 |
| Win Rate | 58.2% | 44.6% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 22.0% | 1.60 | -22.7% |
| `next_close` | 21.9% | 1.60 | -21.9% |
| `t2_open` | 22.1% | 1.61 | -21.4% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 18.3% | 1.98 | -4.5% | 250 |
| 2021 | 44.7% | 2.63 | -10.4% | 248 |
| 2022 | 0.7% | 0.12 | -21.1% | 248 |
| 2023 | 28.7% | 2.50 | -7.1% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 32.7% | 2.27 | -12.6% | 786 |
| bear_sideways | -12.7% | -0.97 | -17.1% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 17/335 trades (sharpe 0.69) |
| execution_delay | PASS | edge survives T+2 execution (100% of next_open sharpe) |
| base_cost_sharpe | PASS | base cost sharpe 1.60 vs threshold 0.00 |
| min_trades | PASS | 335 trades vs minimum 30 |
| min_exposure | PASS | exposure 78% / active days 81% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 47% of gains; 100% of years positive |
| dsr | PASS | DSR 0.997 vs minimum 0.95 |
| pbo | FAIL | PBO 0.666 vs maximum 0.30 |

**Gates passed:** 8/9  •  **Overall:** FAIL
