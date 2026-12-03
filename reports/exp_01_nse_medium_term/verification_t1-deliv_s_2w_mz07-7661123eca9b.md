# Verification Scorecard — t1-deliv_s_2w_mz07-7661123eca9b

- **Strategy:** deliv_s_2w_mz07
- **Family:** delivery_flow
- **Rebalance / top-n:** 2W / 12

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.995 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.521 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 30.7% | 1.82 | -20.6% | 3.58 | 501 |
| `statutory` | 29.7% | 1.77 | -20.8% | 3.57 | 496 |
| `base` | 27.1% | 1.64 | -21.5% | 3.56 | 500 |
| `stress` | 24.3% | 1.49 | -22.5% | 3.54 | 502 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 27.1% | 7.1% |
| Sharpe | 1.64 | 0.53 |
| Profit Factor | 2.78 | 1.11 |
| Win Rate | 73.0% | 42.6% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 27.1% | 1.64 | -21.5% |
| `next_close` | 27.3% | 1.65 | -21.4% |
| `t2_open` | 26.9% | 1.62 | -21.9% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 26.2% | 2.28 | -5.5% | 250 |
| 2021 | 47.5% | 2.29 | -16.2% | 248 |
| 2022 | 1.0% | 0.15 | -16.1% | 248 |
| 2023 | 38.9% | 2.57 | -12.4% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 37.9% | 2.14 | -18.8% | 772 |
| bear_sideways | -6.2% | -0.36 | -13.9% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 25/500 trades (sharpe 0.53) |
| execution_delay | PASS | edge survives T+2 execution (99% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.64 vs threshold 0.00 |
| min_trades | PASS | 500 trades vs minimum 30 |
| dsr | PASS | DSR 0.995 vs minimum 0.95 |
| pbo | FAIL | PBO 0.521 vs maximum 0.30 |

**Gates passed:** 7/8  •  **Overall:** FAIL
