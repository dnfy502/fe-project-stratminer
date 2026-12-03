# Verification Scorecard — t1-weekly_box-3d6077af5a88

- **Strategy:** weekly_box
- **Family:** portfolio_opt
- **Rebalance / top-n:** W / 25

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.592 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.764 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 14.6% | 1.41 | -14.0% | 10.11 | 1940 |
| `statutory` | 11.5% | 1.14 | -16.3% | 9.98 | 1972 |
| `base` | 3.2% | 0.36 | -27.5% | 9.60 | 1983 |
| `stress` | -4.7% | -0.43 | -38.1% | 9.24 | 2001 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 3.2% | -9.6% |
| Sharpe | 0.36 | -0.38 |
| Profit Factor | 1.10 | 0.75 |
| Win Rate | 39.4% | 36.2% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 3.2% | 0.36 | -27.5% |
| `next_close` | 1.8% | 0.23 | -28.7% |
| `t2_open` | 1.6% | 0.20 | -29.2% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 7.8% | 1.55 | -2.7% | 250 |
| 2021 | 2.4% | 0.26 | -10.2% | 248 |
| 2022 | -12.1% | -1.07 | -19.3% | 248 |
| 2023 | 16.9% | 1.60 | -11.8% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 8.5% | 0.85 | -17.2% | 772 |
| bear_sideways | -14.4% | -1.72 | -13.5% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 100/1983 trades (sharpe -0.38) |
| execution_delay | WARN | T+2 execution keeps only 56% of next_open sharpe |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 0.36 vs threshold 0.00 |
| min_trades | PASS | 1983 trades vs minimum 30 |
| dsr | FAIL | DSR 0.592 vs minimum 0.95 |
| pbo | FAIL | PBO 0.764 vs maximum 0.30 |

**Gates passed:** 5/8  •  **Overall:** FAIL
