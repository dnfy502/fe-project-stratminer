# Verification Scorecard — t1-pullback_harvest-c632117c47db

- **Strategy:** pullback_harvest
- **Family:** trend_defense
- **Rebalance / top-n:** W / 20

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.506 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.811 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 13.9% | 0.90 | -21.7% | 13.15 | 1636 |
| `statutory` | 10.1% | 0.68 | -23.1% | 12.94 | 1640 |
| `base` | 0.2% | 0.09 | -37.4% | 12.33 | 1647 |
| `stress` | -9.6% | -0.56 | -51.5% | 11.64 | 1633 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 0.2% | -25.8% |
| Sharpe | 0.09 | -0.48 |
| Profit Factor | 1.00 | 0.64 |
| Win Rate | 49.7% | 47.1% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 0.2% | 0.09 | -37.4% |
| `next_close` | 2.2% | 0.22 | -30.4% |
| `t2_open` | 2.6% | 0.24 | -28.5% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.0% | 0.00 | 0.0% | 250 |
| 2021 | 8.9% | 0.56 | -14.8% | 248 |
| 2022 | -17.5% | -0.77 | -27.9% | 248 |
| 2023 | 12.2% | 0.87 | -16.2% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 6.3% | 0.48 | -23.4% | 772 |
| bear_sideways | -20.7% | -1.16 | -24.2% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 83/1647 trades (sharpe -0.48) |
| execution_delay | PASS | edge survives T+2 execution (264% of next_open sharpe) |
| parameter_stability | PASS | 67% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 0.09 vs threshold 0.00 |
| min_trades | PASS | 1647 trades vs minimum 30 |
| dsr | FAIL | DSR 0.506 vs minimum 0.95 |
| pbo | FAIL | PBO 0.811 vs maximum 0.30 |

**Gates passed:** 5/8  •  **Overall:** FAIL
