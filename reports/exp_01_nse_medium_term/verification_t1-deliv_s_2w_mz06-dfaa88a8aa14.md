# Verification Scorecard — t1-deliv_s_2w_mz06-dfaa88a8aa14

- **Strategy:** deliv_s_2w_mz06
- **Family:** delivery_flow
- **Rebalance / top-n:** 2W / 12

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.994 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.539 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 29.3% | 1.78 | -20.3% | 3.50 | 495 |
| `statutory` | 28.4% | 1.74 | -20.5% | 3.49 | 496 |
| `base` | 26.0% | 1.61 | -21.1% | 3.48 | 495 |
| `stress` | 23.3% | 1.47 | -21.8% | 3.45 | 499 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 26.0% | 6.9% |
| Sharpe | 1.61 | 0.52 |
| Profit Factor | 2.85 | 1.11 |
| Win Rate | 73.5% | 42.9% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 26.0% | 1.61 | -21.1% |
| `next_close` | 25.4% | 1.58 | -21.3% |
| `t2_open` | 24.8% | 1.54 | -21.3% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 25.7% | 2.75 | -4.3% | 250 |
| 2021 | 37.6% | 1.89 | -16.2% | 248 |
| 2022 | 5.4% | 0.38 | -16.0% | 248 |
| 2023 | 38.3% | 2.57 | -11.4% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 35.6% | 2.07 | -18.7% | 772 |
| bear_sideways | -3.7% | -0.20 | -12.2% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 25/495 trades (sharpe 0.52) |
| execution_delay | PASS | edge survives T+2 execution (96% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.61 vs threshold 0.00 |
| min_trades | PASS | 495 trades vs minimum 30 |
| dsr | PASS | DSR 0.994 vs minimum 0.95 |
| pbo | FAIL | PBO 0.539 vs maximum 0.30 |

**Gates passed:** 7/8  •  **Overall:** FAIL
