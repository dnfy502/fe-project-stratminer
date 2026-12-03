# Verification Scorecard — t1-deliv_cheap_harvest_w-38204c8b85df

- **Strategy:** deliv_cheap_harvest_w
- **Family:** delivery_flow
- **Rebalance / top-n:** W / 20

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.352 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.646 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 9.9% | 0.80 | -24.8% | 12.37 | 1580 |
| `statutory` | 6.5% | 0.56 | -29.0% | 12.18 | 1586 |
| `base` | 0.1% | 0.07 | -37.1% | 11.77 | 1579 |
| `stress` | -6.3% | -0.45 | -44.6% | 11.32 | 1572 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 0.1% | -14.8% |
| Sharpe | 0.07 | -0.49 |
| Profit Factor | 1.00 | 0.63 |
| Win Rate | 49.1% | 46.5% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 0.1% | 0.07 | -37.1% |
| `next_close` | 0.5% | 0.11 | -34.5% |
| `t2_open` | -0.9% | -0.01 | -36.7% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.0% | 0.00 | 0.0% | 250 |
| 2021 | 6.4% | 0.50 | -13.9% | 248 |
| 2022 | -23.9% | -1.38 | -29.6% | 248 |
| 2023 | 24.2% | 2.17 | -8.4% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 8.3% | 0.72 | -18.1% | 772 |
| bear_sideways | -25.8% | -1.92 | -25.2% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 79/1579 trades (sharpe -0.49) |
| execution_delay | FAIL | T+2 execution wipes out the edge (sharpe -0.01) |
| parameter_stability | PASS | 83% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 0.07 vs threshold 0.00 |
| min_trades | PASS | 1579 trades vs minimum 30 |
| dsr | FAIL | DSR 0.352 vs minimum 0.95 |
| pbo | FAIL | PBO 0.646 vs maximum 0.30 |

**Gates passed:** 4/8  •  **Overall:** FAIL
