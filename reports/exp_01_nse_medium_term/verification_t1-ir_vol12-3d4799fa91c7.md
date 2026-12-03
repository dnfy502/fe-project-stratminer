# Verification Scorecard — t1-ir_vol12-3d4799fa91c7

- **Strategy:** ir_vol12
- **Family:** portfolio_opt
- **Rebalance / top-n:** M / 20

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.996 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.638 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 10.3% | 1.93 | -6.1% | 2.32 | 243 |
| `statutory` | 9.8% | 1.86 | -6.2% | 2.30 | 242 |
| `base` | 8.5% | 1.62 | -7.0% | 2.28 | 243 |
| `stress` | 7.1% | 1.36 | -8.9% | 2.25 | 243 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 8.5% | 5.5% |
| Sharpe | 1.62 | 0.67 |
| Profit Factor | 3.22 | 2.38 |
| Win Rate | 71.2% | 69.6% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 8.5% | 1.62 | -7.0% |
| `next_close` | 8.2% | 1.56 | -6.9% |
| `t2_open` | 8.5% | 1.62 | -6.9% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.0% | 0.00 | 0.0% | 250 |
| 2021 | 8.3% | 1.68 | -4.9% | 248 |
| 2022 | -0.1% | 0.00 | -4.9% | 248 |
| 2023 | 28.5% | 3.16 | -4.3% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 11.4% | 1.95 | -6.1% | 772 |
| bear_sideways | -1.2% | -0.46 | -2.8% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 13/243 trades (sharpe 0.67) |
| execution_delay | PASS | edge survives T+2 execution (100% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.62 vs threshold 0.00 |
| min_trades | PASS | 243 trades vs minimum 30 |
| dsr | PASS | DSR 0.996 vs minimum 0.95 |
| pbo | FAIL | PBO 0.638 vs maximum 0.30 |

**Gates passed:** 7/8  •  **Overall:** FAIL
