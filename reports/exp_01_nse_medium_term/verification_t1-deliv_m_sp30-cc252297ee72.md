# Verification Scorecard — t1-deliv_m_sp30-cc252297ee72

- **Strategy:** deliv_m_sp30
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 12

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.976 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.547 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 21.7% | 1.41 | -17.3% | 3.25 | 261 |
| `statutory` | 22.0% | 1.43 | -16.6% | 3.25 | 266 |
| `base` | 19.9% | 1.31 | -18.3% | 3.23 | 264 |
| `stress` | 17.5% | 1.17 | -19.3% | 3.21 | 270 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 19.9% | 7.4% |
| Sharpe | 1.31 | 0.56 |
| Profit Factor | 2.86 | 1.11 |
| Win Rate | 64.0% | 43.0% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 19.9% | 1.31 | -18.3% |
| `next_close` | 18.0% | 1.21 | -17.2% |
| `t2_open` | 23.4% | 1.49 | -16.7% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 25.5% | 2.43 | -4.7% | 250 |
| 2021 | 16.0% | 1.02 | -10.1% | 248 |
| 2022 | 2.2% | 0.21 | -18.3% | 248 |
| 2023 | 39.2% | 2.57 | -9.0% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 32.5% | 1.99 | -10.1% | 772 |
| bear_sideways | -16.7% | -1.16 | -19.2% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 14/264 trades (sharpe 0.56) |
| execution_delay | PASS | edge survives T+2 execution (114% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.31 vs threshold 0.00 |
| min_trades | PASS | 264 trades vs minimum 30 |
| dsr | PASS | DSR 0.976 vs minimum 0.95 |
| pbo | FAIL | PBO 0.547 vs maximum 0.30 |

**Gates passed:** 7/8  •  **Overall:** FAIL
