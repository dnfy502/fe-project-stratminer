# Verification Scorecard — t1-mf_acc_trendh_v2-c22171afe1e2

- **Strategy:** mf_acc_trendh_v2
- **Family:** multi_factor
- **Rebalance / top-n:** M / 14

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.996 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.460 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 26.1% | 1.69 | -22.4% | 2.16 | 298 |
| `statutory` | 25.5% | 1.67 | -22.6% | 2.15 | 301 |
| `base` | 23.9% | 1.57 | -23.1% | 2.13 | 293 |
| `stress` | 22.2% | 1.47 | -24.0% | 2.14 | 322 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 23.9% | 9.9% |
| Sharpe | 1.57 | 0.74 |
| Profit Factor | 3.36 | 1.15 |
| Win Rate | 59.4% | 45.4% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 23.9% | 1.57 | -23.1% |
| `next_close` | 24.0% | 1.58 | -22.1% |
| `t2_open` | 24.1% | 1.58 | -22.1% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 15.7% | 1.67 | -4.5% | 250 |
| 2021 | 52.6% | 2.87 | -9.7% | 248 |
| 2022 | -0.8% | 0.06 | -23.1% | 248 |
| 2023 | 34.7% | 2.73 | -6.0% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 36.5% | 2.30 | -12.4% | 786 |
| bear_sideways | -16.3% | -1.09 | -18.7% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 15/293 trades (sharpe 0.74) |
| execution_delay | PASS | edge survives T+2 execution (101% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.57 vs threshold 0.00 |
| min_trades | PASS | 293 trades vs minimum 30 |
| min_exposure | PASS | exposure 78% / active days 81% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 49% of gains; 75% of years positive |
| dsr | PASS | DSR 0.996 vs minimum 0.95 |
| pbo | FAIL | PBO 0.460 vs maximum 0.30 |

**Gates passed:** 9/10  •  **Overall:** FAIL
