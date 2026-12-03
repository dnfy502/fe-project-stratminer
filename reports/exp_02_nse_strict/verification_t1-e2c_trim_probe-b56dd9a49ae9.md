# Verification Scorecard — t1-e2c_trim_probe-b56dd9a49ae9

- **Strategy:** e2c_trim_probe
- **Family:** exp2_crisis
- **Rebalance / top-n:** M / 44

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.967 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.576 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 21.2% | 1.53 | -18.3% | 4.42 | 1195 |
| `statutory` | 19.5% | 1.43 | -18.4% | 4.42 | 1193 |
| `base` | 15.0% | 1.14 | -21.3% | 4.42 | 1199 |
| `stress` | 10.4% | 0.82 | -25.3% | 4.40 | 1197 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 15.0% | 3.2% |
| Sharpe | 1.14 | 0.31 |
| Profit Factor | 1.69 | 1.06 |
| Win Rate | 54.7% | 55.8% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 15.0% | 1.14 | -21.3% |
| `next_close` | 14.2% | 1.08 | -20.5% |
| `t2_open` | 14.3% | 1.08 | -20.8% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 9.9% | 0.84 | -18.8% | 250 |
| 2021 | 31.4% | 1.97 | -9.9% | 248 |
| 2022 | -8.6% | -0.58 | -15.9% | 248 |
| 2023 | 33.1% | 2.49 | -8.7% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 26.1% | 1.89 | -13.3% | 786 |
| bear_sideways | -19.7% | -1.47 | -16.8% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 60/1199 trades (sharpe 0.31) |
| execution_delay | PASS | edge survives T+2 execution (95% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.14 vs threshold 0.00 |
| min_trades | PASS | 1199 trades vs minimum 30 |
| min_exposure | PASS | exposure 64% / active days 98% vs minimum 55% |
| temporal_stability | PASS | dominant year 2023 carries 43% of gains; 75% of years positive |
| dsr | PASS | DSR 0.967 vs minimum 0.95 |
| pbo | FAIL | PBO 0.576 vs maximum 0.30 |

**Gates passed:** 8/10  •  **Overall:** FAIL
