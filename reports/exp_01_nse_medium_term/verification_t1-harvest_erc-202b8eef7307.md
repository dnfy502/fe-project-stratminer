# Verification Scorecard — t1-harvest_erc-202b8eef7307

- **Strategy:** harvest_erc
- **Family:** portfolio_opt
- **Rebalance / top-n:** M / 40

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.959 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.694 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 15.0% | 1.47 | -16.3% | 3.55 | 1128 |
| `statutory` | 13.7% | 1.36 | -17.0% | 3.52 | 1122 |
| `base` | 11.5% | 1.16 | -17.9% | 3.49 | 1125 |
| `stress` | 9.2% | 0.95 | -19.2% | 3.46 | 1115 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 11.5% | 4.5% |
| Sharpe | 1.16 | 0.21 |
| Profit Factor | 2.11 | 1.41 |
| Win Rate | 56.1% | 53.7% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 11.5% | 1.16 | -17.9% |
| `next_close` | 11.1% | 1.12 | -17.6% |
| `t2_open` | 10.9% | 1.11 | -17.3% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 14.5% | 2.34 | -3.5% | 250 |
| 2021 | 10.7% | 0.99 | -10.8% | 248 |
| 2022 | -3.0% | -0.19 | -14.5% | 248 |
| 2023 | 25.8% | 2.56 | -6.1% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 19.3% | 1.84 | -10.9% | 772 |
| bear_sideways | -12.6% | -1.40 | -12.3% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 57/1125 trades (sharpe 0.21) |
| execution_delay | PASS | edge survives T+2 execution (95% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.16 vs threshold 0.00 |
| min_trades | PASS | 1125 trades vs minimum 30 |
| dsr | PASS | DSR 0.959 vs minimum 0.95 |
| pbo | FAIL | PBO 0.694 vs maximum 0.30 |

**Gates passed:** 6/8  •  **Overall:** FAIL
