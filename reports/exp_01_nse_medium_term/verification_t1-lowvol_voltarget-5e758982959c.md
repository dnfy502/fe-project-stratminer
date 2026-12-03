# Verification Scorecard — t1-lowvol_voltarget-5e758982959c

- **Strategy:** lowvol_voltarget
- **Family:** trend_defense
- **Rebalance / top-n:** M / 100

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.987 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.713 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 8.8% | 1.73 | -7.0% | 1.12 | 1888 |
| `statutory` | 7.9% | 1.57 | -7.6% | 1.12 | 1893 |
| `base` | 6.9% | 1.38 | -8.1% | 1.11 | 1876 |
| `stress` | 6.0% | 1.20 | -9.3% | 1.11 | 1869 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 6.9% | 2.9% |
| Sharpe | 1.38 | 0.24 |
| Profit Factor | 2.29 | 1.53 |
| Win Rate | 60.9% | 58.9% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 6.9% | 1.38 | -8.1% |
| `next_close` | 6.8% | 1.37 | -8.3% |
| `t2_open` | 6.9% | 1.39 | -7.8% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 7.2% | 1.97 | -2.3% | 250 |
| 2021 | 11.9% | 2.27 | -3.9% | 248 |
| 2022 | -2.1% | -0.32 | -7.3% | 248 |
| 2023 | 11.3% | 2.30 | -4.1% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 11.4% | 2.24 | -4.6% | 772 |
| bear_sideways | -8.4% | -1.76 | -8.1% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 94/1876 trades (sharpe 0.24) |
| execution_delay | PASS | edge survives T+2 execution (100% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.38 vs threshold 0.00 |
| min_trades | PASS | 1876 trades vs minimum 30 |
| dsr | PASS | DSR 0.987 vs minimum 0.95 |
| pbo | FAIL | PBO 0.713 vs maximum 0.30 |

**Gates passed:** 6/8  •  **Overall:** FAIL
