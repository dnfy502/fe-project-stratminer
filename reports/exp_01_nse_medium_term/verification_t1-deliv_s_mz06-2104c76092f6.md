# Verification Scorecard — t1-deliv_s_mz06-2104c76092f6

- **Strategy:** deliv_s_mz06
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 12

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.980 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.597 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 24.1% | 1.50 | -18.0% | 3.15 | 272 |
| `statutory` | 23.2% | 1.45 | -18.3% | 3.15 | 271 |
| `base` | 21.0% | 1.34 | -18.5% | 3.14 | 278 |
| `stress` | 18.7% | 1.21 | -19.1% | 3.11 | 271 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 21.0% | 8.7% |
| Sharpe | 1.34 | 0.63 |
| Profit Factor | 3.00 | 1.13 |
| Win Rate | 67.3% | 43.7% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 21.0% | 1.34 | -18.5% |
| `next_close` | 20.2% | 1.29 | -17.9% |
| `t2_open` | 25.4% | 1.53 | -15.4% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 25.9% | 2.72 | -4.4% | 250 |
| 2021 | 16.1% | 0.99 | -8.6% | 248 |
| 2022 | 10.6% | 0.60 | -18.5% | 248 |
| 2023 | 32.9% | 2.21 | -11.4% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 34.2% | 2.04 | -9.5% | 772 |
| bear_sideways | -17.6% | -1.15 | -19.8% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 14/278 trades (sharpe 0.63) |
| execution_delay | PASS | edge survives T+2 execution (114% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.34 vs threshold 0.00 |
| min_trades | PASS | 278 trades vs minimum 30 |
| dsr | PASS | DSR 0.980 vs minimum 0.95 |
| pbo | FAIL | PBO 0.597 vs maximum 0.30 |

**Gates passed:** 7/8  •  **Overall:** FAIL
