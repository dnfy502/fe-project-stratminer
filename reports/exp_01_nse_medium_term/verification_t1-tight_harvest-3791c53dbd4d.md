# Verification Scorecard — t1-tight_harvest-3791c53dbd4d

- **Strategy:** tight_harvest
- **Family:** portfolio_opt
- **Rebalance / top-n:** M / 40

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.856 |
| Effective trials ($N_{\text{eff}}$) | 3.00 |
| CSCV PBO | 0.677 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 13.5% | 1.35 | -16.5% | 4.49 | 1253 |
| `statutory` | 12.1% | 1.22 | -17.3% | 4.46 | 1246 |
| `base` | 9.4% | 0.97 | -19.4% | 4.42 | 1248 |
| `stress` | 6.5% | 0.69 | -22.7% | 4.38 | 1256 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 9.4% | 2.7% |
| Sharpe | 0.97 | 0.13 |
| Profit Factor | 1.68 | 1.18 |
| Win Rate | 53.8% | 51.3% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 9.4% | 0.97 | -19.4% |
| `next_close` | 9.1% | 0.95 | -18.7% |
| `t2_open` | 9.1% | 0.94 | -18.2% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 14.3% | 2.41 | -3.0% | 250 |
| 2021 | 6.0% | 0.59 | -12.0% | 248 |
| 2022 | -6.1% | -0.48 | -15.0% | 248 |
| 2023 | 25.8% | 2.47 | -7.4% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 16.0% | 1.56 | -12.0% | 772 |
| bear_sideways | -12.5% | -1.44 | -12.2% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 63/1248 trades (sharpe 0.13) |
| execution_delay | PASS | edge survives T+2 execution (97% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 0.97 vs threshold 0.00 |
| min_trades | PASS | 1248 trades vs minimum 30 |
| dsr | FAIL | DSR 0.856 vs minimum 0.95 |
| pbo | FAIL | PBO 0.677 vs maximum 0.30 |

**Gates passed:** 5/8  •  **Overall:** FAIL
