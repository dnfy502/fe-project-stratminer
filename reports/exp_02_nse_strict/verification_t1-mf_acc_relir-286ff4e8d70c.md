# Verification Scorecard — t1-mf_acc_relir-286ff4e8d70c

- **Strategy:** mf_acc_relir
- **Family:** multi_factor
- **Rebalance / top-n:** M / 14

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.994 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.509 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 25.9% | 1.62 | -23.4% | 2.14 | 284 |
| `statutory` | 24.8% | 1.56 | -24.1% | 2.14 | 315 |
| `base` | 23.2% | 1.47 | -25.1% | 2.12 | 286 |
| `stress` | 21.5% | 1.37 | -26.1% | 2.12 | 298 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 23.2% | 9.2% |
| Sharpe | 1.47 | 0.67 |
| Profit Factor | 3.09 | 1.13 |
| Win Rate | 56.3% | 45.1% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 23.2% | 1.47 | -25.1% |
| `next_close` | 23.5% | 1.50 | -24.0% |
| `t2_open` | 24.1% | 1.52 | -23.2% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 14.9% | 1.46 | -5.8% | 250 |
| 2021 | 46.6% | 2.34 | -12.5% | 248 |
| 2022 | -1.0% | 0.04 | -23.3% | 248 |
| 2023 | 38.5% | 2.82 | -5.7% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 35.0% | 2.09 | -14.0% | 786 |
| bear_sideways | -14.7% | -0.99 | -18.9% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 15/286 trades (sharpe 0.67) |
| execution_delay | PASS | edge survives T+2 execution (103% of next_open sharpe) |
| base_cost_sharpe | PASS | base cost sharpe 1.47 vs threshold 0.00 |
| min_trades | PASS | 286 trades vs minimum 30 |
| min_exposure | PASS | exposure 78% / active days 81% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 45% of gains; 75% of years positive |
| dsr | PASS | DSR 0.994 vs minimum 0.95 |
| pbo | FAIL | PBO 0.509 vs maximum 0.30 |

**Gates passed:** 8/9  •  **Overall:** FAIL
