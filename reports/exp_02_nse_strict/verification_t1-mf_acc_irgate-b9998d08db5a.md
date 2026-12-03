# Verification Scorecard — t1-mf_acc_irgate-b9998d08db5a

- **Strategy:** mf_acc_irgate
- **Family:** multi_factor
- **Rebalance / top-n:** M / 14

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.997 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.524 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 27.4% | 1.74 | -24.1% | 2.16 | 307 |
| `statutory` | 26.8% | 1.70 | -24.5% | 2.16 | 307 |
| `base` | 24.9% | 1.61 | -25.5% | 2.15 | 313 |
| `stress` | 23.2% | 1.50 | -26.2% | 2.15 | 321 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 24.9% | 9.5% |
| Sharpe | 1.61 | 0.70 |
| Profit Factor | 3.28 | 1.14 |
| Win Rate | 57.8% | 45.0% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 24.9% | 1.61 | -25.5% |
| `next_close` | 25.1% | 1.61 | -24.1% |
| `t2_open` | 25.6% | 1.64 | -23.5% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 18.1% | 1.88 | -4.8% | 250 |
| 2021 | 61.4% | 3.06 | -9.5% | 248 |
| 2022 | -5.4% | -0.19 | -24.5% | 248 |
| 2023 | 35.4% | 2.75 | -5.4% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 38.4% | 2.32 | -14.1% | 786 |
| bear_sideways | -16.7% | -1.16 | -19.1% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 16/313 trades (sharpe 0.70) |
| execution_delay | PASS | edge survives T+2 execution (102% of next_open sharpe) |
| base_cost_sharpe | PASS | base cost sharpe 1.61 vs threshold 0.00 |
| min_trades | PASS | 313 trades vs minimum 30 |
| min_exposure | PASS | exposure 78% / active days 81% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 51% of gains; 75% of years positive |
| dsr | PASS | DSR 0.997 vs minimum 0.95 |
| pbo | FAIL | PBO 0.524 vs maximum 0.30 |

**Gates passed:** 8/9  •  **Overall:** FAIL
