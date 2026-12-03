# Verification Scorecard — t1-deliv_m8_mz07-6f589377b9e8

- **Strategy:** deliv_m8_mz07
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 8

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.981 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.524 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 24.4% | 1.51 | -18.6% | 3.02 | 182 |
| `statutory` | 23.6% | 1.47 | -18.9% | 3.01 | 181 |
| `base` | 21.4% | 1.35 | -19.8% | 3.00 | 181 |
| `stress` | 21.6% | 1.36 | -20.0% | 2.96 | 184 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 21.4% | 8.2% |
| Sharpe | 1.35 | 0.60 |
| Profit Factor | 3.09 | 1.12 |
| Win Rate | 68.0% | 42.2% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 21.4% | 1.35 | -19.8% |
| `next_close` | 20.4% | 1.30 | -18.6% |
| `t2_open` | 26.2% | 1.54 | -15.5% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 26.8% | 2.46 | -4.2% | 250 |
| 2021 | 14.6% | 0.97 | -9.2% | 248 |
| 2022 | 5.4% | 0.37 | -19.6% | 248 |
| 2023 | 41.8% | 2.49 | -8.1% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 34.8% | 2.06 | -9.2% | 772 |
| bear_sideways | -17.0% | -1.13 | -20.2% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 10/181 trades (sharpe 0.60) |
| execution_delay | PASS | edge survives T+2 execution (114% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.35 vs threshold 0.00 |
| min_trades | PASS | 181 trades vs minimum 30 |
| dsr | PASS | DSR 0.981 vs minimum 0.95 |
| pbo | FAIL | PBO 0.524 vs maximum 0.30 |

**Gates passed:** 7/8  •  **Overall:** FAIL
