## Drift detection, strong drift (seeds 1, 2, 3)

42 scenario runs (6 clean), 4,000 records per side, JSON and logfmt.

| drift kind | planted | TP | FP | FN | precision | recall |
|---|---:|---:|---:|---:|---:|---:|
| new_field | 12 | 12 | 0 | 0 | 1.000 | 1.000 |
| missing_field | 12 | 12 | 0 | 0 | 1.000 | 1.000 |
| presence_change | 12 | 12 | 0 | 0 | 1.000 | 1.000 |
| type_drift | 12 | 12 | 0 | 0 | 1.000 | 1.000 |
| timestamp_format_change | 12 | 12 | 0 | 0 | 1.000 | 1.000 |
| cardinality_spike | 12 | 12 | 0 | 0 | 1.000 | 1.000 |
| enum_new_values | 12 | 12 | 0 | 0 | 1.000 | 1.000 |
| numeric_range_shift | 12 | 12 | 0 | 0 | 1.000 | 1.000 |
| new_template | 12 | 12 | 0 | 0 | 1.000 | 1.000 |
| **all** | 108 | 108 | 0 | 0 | 1.000 | 1.000 |

Findings on clean (no drift) scenarios: 0 across 6 runs.

## Drift detection, subtle drift (seeds 1, 2, 3)

42 scenario runs (6 clean), 4,000 records per side, JSON and logfmt.

| drift kind | planted | TP | FP | FN | precision | recall |
|---|---:|---:|---:|---:|---:|---:|
| new_field | 12 | 12 | 0 | 0 | 1.000 | 1.000 |
| missing_field | 12 | 12 | 0 | 0 | 1.000 | 1.000 |
| presence_change | 12 | 12 | 0 | 0 | 1.000 | 1.000 |
| type_drift | 12 | 12 | 0 | 0 | 1.000 | 1.000 |
| timestamp_format_change | 12 | 12 | 0 | 0 | 1.000 | 1.000 |
| cardinality_spike | 12 | 12 | 0 | 0 | 1.000 | 1.000 |
| enum_new_values | 12 | 12 | 0 | 0 | 1.000 | 1.000 |
| numeric_range_shift | 12 | 4 | 0 | 8 | 1.000 | 0.333 |
| new_template | 12 | 12 | 0 | 0 | 1.000 | 1.000 |
| **all** | 108 | 100 | 0 | 8 | 1.000 | 0.926 |

Findings on clean (no drift) scenarios: 0 across 6 runs.

Missed planted events (first 20):

- seed 100 json: numeric_range_shift on `latency_ms`
- seed 100 logfmt: numeric_range_shift on `latency_ms`
- seed 201 json: numeric_range_shift on `queue_depth`
- seed 201 logfmt: numeric_range_shift on `queue_depth`
- seed 302 json: numeric_range_shift on `queue_depth`
- seed 305 json: numeric_range_shift on `latency_ms`
- seed 302 logfmt: numeric_range_shift on `queue_depth`
- seed 305 logfmt: numeric_range_shift on `latency_ms`

## HyperLogLog error (p=12, 4096 registers, theoretical standard error 1.62%)

| true distinct | mean abs rel error | max abs rel error | mean signed error |
|---:|---:|---:|---:|
| 100 | 0.00% | 0.00% | +0.00% |
| 1,000 | 0.57% | 1.24% | +0.26% |
| 10,000 | 3.39% | 3.78% | +0.87% |
| 100,000 | 1.24% | 1.58% | +0.19% |
| 1,000,000 | 1.37% | 1.81% | +0.17% |

## Template mining (20,000 messages per run)

| family | true templates | mined clusters (mean) | grouping accuracy | template accuracy |
|---|---:|---:|---:|---:|
| app (checkout) | 17 | 16.0 | 0.815 | 0.882 |
| sshd (syslog) | 4 | 4.0 | 1.000 | 1.000 |
| worker (text) | 4 | 4.0 | 1.000 | 1.000 |

_Synthetic data only. The same author wrote the generator and the detector; these numbers are a regression baseline, not a real-world benchmark._
