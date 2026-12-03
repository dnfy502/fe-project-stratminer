# Verification Scorecard — t1-mf_acc_fill_v2-7375fa82978e

- **Strategy:** mf_acc_fill_v2
- **Family:** multi_factor
- **Rebalance / top-n:** M / 14

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.998 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.522 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 25.9% | 1.84 | -18.2% | 3.10 | 344 |
| `statutory` | 24.8% | 1.75 | -20.2% | 3.14 | 322 |
| `base` | 22.8% | 1.64 | -20.1% | 3.09 | 334 |
| `stress` | 19.9% | 1.44 | -23.4% | 3.12 | 344 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 22.8% | 9.2% |
| Sharpe | 1.64 | 0.75 |
| Profit Factor | 3.07 | 1.15 |
| Win Rate | 54.8% | 46.0% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 22.8% | 1.64 | -20.1% |
| `next_close` | 21.6% | 1.56 | -19.2% |
| `t2_open` | 22.3% | 1.63 | -20.5% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 21.5% | 2.33 | -4.3% | 250 |
| 2021 | 34.2% | 2.06 | -12.0% | 248 |
| 2022 | 4.1% | 0.32 | -18.1% | 248 |
| 2023 | 34.3% | 2.85 | -7.2% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 32.9% | 2.25 | -12.8% | 786 |
| bear_sideways | -10.5% | -0.79 | -15.2% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 17/334 trades (sharpe 0.75) |
| execution_delay | PASS | edge survives T+2 execution (99% of next_open sharpe) |
| base_cost_sharpe | PASS | base cost sharpe 1.64 vs threshold 0.00 |
| min_trades | PASS | 334 trades vs minimum 30 |
| min_exposure | PASS | exposure 79% / active days 81% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 36% of gains; 100% of years positive |
| dsr | PASS | DSR 0.998 vs minimum 0.95 |
| pbo | FAIL | PBO 0.522 vs maximum 0.30 |

**Gates passed:** 8/9  •  **Overall:** FAIL
