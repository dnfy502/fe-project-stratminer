# Verification Scorecard — t1-ramp20-a60be489db21

- **Strategy:** ramp20
- **Family:** portfolio_opt
- **Rebalance / top-n:** M / 20

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.999 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.539 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 12.3% | 2.24 | -6.1% | 2.52 | 263 |
| `statutory` | 11.7% | 2.14 | -6.4% | 2.51 | 259 |
| `base` | 10.2% | 1.88 | -7.4% | 2.49 | 262 |
| `stress` | 8.6% | 1.60 | -9.3% | 2.46 | 262 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 10.2% | 6.4% |
| Sharpe | 1.88 | 1.23 |
| Profit Factor | 3.42 | 1.37 |
| Win Rate | 71.4% | 23.5% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 10.2% | 1.88 | -7.4% |
| `next_close` | 9.8% | 1.80 | -7.1% |
| `t2_open` | 10.0% | 1.84 | -7.1% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 6.9% | 2.85 | -0.6% | 250 |
| 2021 | 8.1% | 1.69 | -4.8% | 248 |
| 2022 | -0.5% | -0.10 | -5.2% | 248 |
| 2023 | 28.6% | 3.15 | -4.4% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 13.6% | 2.25 | -6.5% | 772 |
| bear_sideways | -1.2% | -0.43 | -2.8% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 14/262 trades (sharpe 1.23) |
| execution_delay | PASS | edge survives T+2 execution (98% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.88 vs threshold 0.00 |
| min_trades | PASS | 262 trades vs minimum 30 |
| dsr | PASS | DSR 0.999 vs minimum 0.95 |
| pbo | FAIL | PBO 0.539 vs maximum 0.30 |

**Gates passed:** 7/8  •  **Overall:** FAIL
