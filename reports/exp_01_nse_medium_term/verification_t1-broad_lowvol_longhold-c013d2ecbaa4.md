# Verification Scorecard — t1-broad_lowvol_longhold-c013d2ecbaa4

- **Strategy:** broad_lowvol_longhold
- **Family:** trend_defense
- **Rebalance / top-n:** M / 100

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.986 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.513 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 24.9% | 1.66 | -19.8% | 2.96 | 2045 |
| `statutory` | 23.5% | 1.58 | -20.5% | 2.97 | 2059 |
| `base` | 20.8% | 1.43 | -21.7% | 2.95 | 2073 |
| `stress` | 18.0% | 1.26 | -23.2% | 2.94 | 2072 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 20.8% | 9.1% |
| Sharpe | 1.43 | 0.69 |
| Profit Factor | 2.40 | 1.14 |
| Win Rate | 71.3% | 51.0% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 20.8% | 1.43 | -21.7% |
| `next_close` | 21.3% | 1.45 | -21.1% |
| `t2_open` | 21.4% | 1.47 | -20.3% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 24.6% | 2.08 | -6.7% | 250 |
| 2021 | 35.0% | 2.25 | -10.3% | 248 |
| 2022 | -1.5% | 0.02 | -21.1% | 248 |
| 2023 | 28.7% | 2.46 | -9.2% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 33.5% | 2.24 | -12.4% | 772 |
| bear_sideways | -16.3% | -1.05 | -19.9% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 104/2073 trades (sharpe 0.69) |
| execution_delay | PASS | edge survives T+2 execution (103% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.43 vs threshold 0.00 |
| min_trades | PASS | 2073 trades vs minimum 30 |
| dsr | PASS | DSR 0.986 vs minimum 0.95 |
| pbo | FAIL | PBO 0.513 vs maximum 0.30 |

**Gates passed:** 7/8  •  **Overall:** FAIL
