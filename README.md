# log-schema

Log format inference and schema drift detection for SRE and observability work. Point it at log files and it tells you what format each line is in, what fields exist, their types, how often they appear, how many distinct values they have and which message templates the free text follows. Point it at a baseline and a current sample and it tells you what changed, how bad it is and why it matters, before a parser, a dashboard or a metrics bill finds out for you.

Pure Python standard library. No runtime dependencies.

![Drift overview](docs/overview.png)

## What it does

- **Format sniffing** per file with a confidence score (share of the first 200 non-empty lines that parsed as the winning format). Every line is still parsed on its own, so mixed files (a container's stdout with JSON, text and syslog interleaved) are split into one stream per format.
- **Formats:** JSON lines, logfmt (`key=value`), nginx/Apache combined and common access logs, syslog RFC 3164 and RFC 5424 (structured data becomes `sd.<id>.<param>` fields), `TIMESTAMP LEVEL message` text logs, and anything else as `message`. Plain or gzipped (detected by magic bytes, not extension), streamed line by line.
- **Schema inference:** nested JSON flattened to dotted paths; types `int`, `float`, `bool`, `string`, `timestamp` (with the detected format, such as `%Y-%m-%dT%H:%M:%S.%fZ`, `%d/%b/%Y:%H:%M:%S %z` or `epoch_ms`), `ip`, `uuid`, `enum` (low cardinality strings), `null`, `array`; presence rate; cardinality estimate (HyperLogLog); numeric min, max, mean and quantiles; up to three example values with secrets and PII redacted.
- **Drift detection** between a baseline and a current sample: new fields, missing fields, presence-rate change, type drift (for example an int that starts arriving as a string), timestamp format change, cardinality spike (possible high-cardinality label explosion), new enum values, numeric range shift, new message templates and formats appearing or disappearing. Each finding has a severity and a plain explanation.
- **Template mining** on free-text message fields with a Drain-style parse tree, to show the message shapes and flag new ones.
- **Parser configs** from the inferred schema: a JSON Schema (draft 2020-12), a field mapping table with suggested index types and handling notes, and Vector (VRL) and Logstash snippets that are clearly labelled as starting points.
- **Outputs:** text, JSON, Markdown, and a self-contained frosted-glass HTML report (light and dark, no external URLs or fonts).

## Quickstart

```bash
python -m pip install -e ".[dev]"

# write synthetic example logs (documentation IPs, example.com domains)
log-schema synth --out-dir examples

# what is in these logs?
log-schema infer examples/mixed.log
log-schema infer examples/access.log examples/auth.log --format md

# did the shape change? exit 1 if anything is high severity
log-schema diff examples/baseline.jsonl examples/current.jsonl --fail-on high
log-schema diff examples/baseline.jsonl examples/current.jsonl --format html --out out/drift.html

# save a baseline once, diff against it later (the state file holds the sketches, not the logs)
log-schema infer logs/yesterday/ --save out/baseline.schema.json --out out/infer.txt
log-schema diff out/baseline.schema.json logs/today/ --fail-on medium

# message templates and parser configs
log-schema templates examples/auth.log --top 20
log-schema generate examples/baseline.jsonl --out-dir out/configs

# evaluation on synthetic data
log-schema eval --seeds 1 2 3
```

`python -m log_schema ...` works the same as the `log-schema` script. Inputs may be files, directories (non-hidden files, not recursive) or `.gz` files. `--max-lines N` caps lines per file. `--format text|json|md|html` and `--out FILE` work on `infer`, `diff` and `templates`.

**Exit codes:** `0` ok, `1` a finding at or above `--fail-on` (`low`, `medium`, `high`; default `never`), `2` bad input (missing file, unreadable state file).

The examples in `examples/` were written by `log-schema synth`; `examples/planted.json` lists the nine drift events planted in `current.jsonl`, and `diff` finds all nine.

| | |
|---|---|
| ![Drift findings](docs/drift.png) | ![Fields](docs/fields.png) |
| ![Templates](docs/templates.png) | ![Configs](docs/configs.png) |
| ![Dark theme](docs/overview-dark.png) | ![Narrow screen](docs/mobile.png) |

Sample reports: [`docs/sample-report.html`](docs/sample-report.html) (diff) and [`docs/sample-infer.html`](docs/sample-infer.html) (infer on the mixed file).

## How it works

### HyperLogLog cardinality (`hll.py`)

Written from the published algorithm. Each value is hashed to 64 bits (BLAKE2b). The top `p = 12` bits pick one of 4096 one-byte registers, and each register keeps the largest rank (position of the first 1 bit) it has seen. The estimate is the bias-corrected harmonic mean of `2^-register`; while many registers are still empty, linear counting takes over (the small-range correction from the original paper). No large-range correction is needed with a 64-bit hash.

Two additions: an **exact mode** that stores the hashes and reports an exact count until 512 distinct values (most log fields never leave it), and **merge** by register-wise maximum.

**Error bound:** relative standard error `1.04 / sqrt(4096) = 1.63%`, so about 95% of estimates land within 3.25%. `tests/test_hll.py` checks every run within 3 standard errors and the mean absolute error within 1.5 standard errors at 2k, 9k, 20k and 100k distinct values over six seeds. The error is largest around 10,000 distinct values, where the linear counting estimate hands over to the raw estimate (`2.5 * m`); HLL++ fixes this with empirical bias tables, which are not implemented here. In the eval below, 10,000 distinct values gives 3.4% mean absolute error over three seeds, above the nominal bound; 100,000 and 1,000,000 are back near 1.3%.

### Numeric quantiles (`sketch.py`)

Exact count, min, max and mean (Welford), plus a fixed reservoir of 512 values (Vitter's Algorithm R) for quantiles. Every value has the same chance of being in the sample, so sample quantiles are unbiased; the rank error of quantile `q` has standard deviation about `sqrt(q(1-q)/512)`: 2.2 points of rank at the median, 1.0 at p95. Reservoirs merge by weighted sampling without replacement, each kept value weighing `count / sample size` of its side. The RNG is seeded from the field name, so runs repeat exactly. This is simpler than KLL or t-digest and less accurate in the far tails (p99 rests on about 5 sampled values).

### Template mining (`drain.py`)

Written from the published description of Drain:

1. Split the message on whitespace and mask obvious variables (numbers with optional units, hex, UUIDs, IPv4/IPv6 with port, dates, times; in `key=value` only the value).
2. Walk a fixed-depth tree: first by token count, then by the first two tokens. Tokens with digits go down a `<*>` branch, and a node with 100 children sends new tokens to `<*>`.
3. In the leaf, pick the cluster whose template matches the most positions (a `<*>` matches anything). At similarity 0.5 or more, merge and turn differing positions into `<*>`; otherwise start a new cluster, up to 1000 clusters per stream (then lines are only counted as overflow).

In `diff`, a current template is "new" when no baseline template has the same length with every position equal or a wildcard on either side, and it covers at least 0.5% of messages.

### Drift rules (`diff.py`)

Every rule has an explicit threshold in `DiffConfig`. Streams with fewer than 30 records are skipped.

| kind | fires when | severity |
|---|---|---|
| `new_field` | absent in baseline, present in at least 1% of current records (5+ records) | medium if present in 50%+, else low |
| `missing_field` | present in baseline (5+ records, enough that 10+ were expected now), absent now | high if baseline presence was 90%+, else medium |
| `presence_change` | presence moved by 10+ points and a two-proportion z score of 4+ | medium if 30+ points, else low |
| `type_drift` | a type under 1% of baseline values is now 5%+ (5+ values) | high; low for int to float |
| `timestamp_format_change` | a timestamp format under 1% of baseline values is now 5%+ | high |
| `cardinality_spike` | distinct count is 50+, at least 4x the baseline, and distinct-per-record at least 2x | high at 1000+ distinct, else medium |
| `enum_new_values` | baseline was an enum (at most 20 string values) and a new value has 0.5%+ of records (5+) | medium |
| `numeric_range_shift` | median moved by 0.75+ baseline IQR and 25%+, or p99 moved 3x either way | medium |
| `new_template` | see above | medium if 5%+ of messages, else low |
| `format_change` | a format stream with 30+ records appeared or disappeared | medium |

A cardinality spike on an enum field suppresses the `enum_new_values` finding for the same field, since the spike already explains it.

### Bounded memory

Memory depends on the number of fields and templates, not on the number of lines: at most 500 fields per stream (`--max-fields`), per field one HLL (exact set up to 512 hashes, then 4 KiB), one 512-value reservoir if numeric, at most 64 tracked distinct strings, 3 examples; at most 1000 templates per stream; lines cut at 64 KiB; strings over 256 characters skip type detection. `tests/test_memory.py` streams about 338 MB of generated JSON (40,000 lines with 8 KiB payloads, from a Python generator, nothing written to disk) and checks that the traced peak stays within a small constant of the peak at one tenth of the volume and under 64 MB. Measured locally: about 5.4 MB of traced peak at 34 MB of input and 5.5 MB at 338 MB.

### Redaction

Examples, enum values, templates and template examples pass through `redact.py` before they are printed or saved: fields named like credentials (`password`, `token`, `api_key`, `authorization`, `cookie`, `session_id`, ...) become `<redacted>`, and emails, bearer tokens, JWTs, AWS key ids, common vendor key prefixes, `secret=...` style pairs, 40+ character hex strings and Luhn-valid card numbers are replaced by placeholders. It is a best-effort output filter, not a DLP system. Raw values are hashed into the HyperLogLog sketch but never stored in a saved state file.

## Evaluation

`log-schema eval --seeds 1 2 3` (full output: [`docs/eval.md`](docs/eval.md)). The generator (`synth.py`) builds a checkout-service log with 21 fields, then plants drift into the current sample. For each seed and each format (JSON and logfmt) there are 6 scenarios with 3 drift events each, on distinct fields, with the 9 kinds handed out evenly, plus 1 clean scenario (same spec, different random sample). A finding counts as a true positive when its (kind, field) matches a planted event; any other finding is a false positive. 4,000 records per side.

"Strong" drift is an obvious break (a type change on 60% of values, a 3x scale, a field gone). "Subtle" drift is a partial rollout or small change: new field on 5% of records, presence 100% to 80%, type change on 10% of values, timestamp format on 20% of records, distinct values 40 to 200, a new enum value at 1%, a 1.5x numeric scale, a new template at 1% of messages.

### Drift detection, strong drift (seeds 1, 2, 3)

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

### Drift detection, subtle drift (seeds 1, 2, 3)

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

### HyperLogLog error (p=12, 4096 registers, theoretical standard error 1.62%)

| true distinct | mean abs rel error | max abs rel error | mean signed error |
|---:|---:|---:|---:|
| 100 | 0.00% | 0.00% | +0.00% |
| 1,000 | 0.57% | 1.24% | +0.26% |
| 10,000 | 3.39% | 3.78% | +0.87% |
| 100,000 | 1.24% | 1.58% | +0.19% |
| 1,000,000 | 1.37% | 1.81% | +0.17% |

### Template mining (20,000 messages per run)

| family | true templates | mined clusters (mean) | grouping accuracy | template accuracy |
|---|---:|---:|---:|---:|
| app (checkout) | 17 | 16.0 | 0.815 | 0.882 |
| sshd (syslog) | 4 | 4.0 | 1.000 | 1.000 |
| worker (text) | 4 | 4.0 | 1.000 | 1.000 |

**One author wrote the generator and the detector.** These numbers show that the rules do what they say on the data they were designed around, and they serve as a regression baseline. They are not evidence about real production logs, where fields are messier, drift is gradual and "expected" changes (a deploy that adds a field on purpose) are common. The `numeric_range_shift` threshold was lowered from 1.0 to 0.75 baseline IQR after looking at this eval (an int field scaled by 0.3 was missed at 1.0); the subtle 1.5x scale on a wide lognormal moves the median by about 0.7 IQR, so most of those are still missed (4 of 12 caught), and the table shows it. The template accuracy loss is the hit/miss merge described under Limits.

## Limits

- Field paths are per format stream; the same field name in JSON and in logfmt are two different fields.
- Types are decided per value; a field whose values legitimately mix (an ID that is sometimes numeric) shows as `mixed(...)` and may raise type drift if the mix changes.
- JSON strings that look like numbers stay strings (that is how int-to-string drift is caught), so a producer that always quoted numbers is typed `string`.
- Epoch numbers count as timestamps only when the field name looks like a time field (`ts`, `time`, `timestamp`, `*_at`, ...).
- Drain needs constant leading tokens: a variable without digits in the first two tokens (`user alice logged in`) splits into one template per value. Two templates that differ in one word (`cache lookup hit` / `cache lookup miss`) merge at the default similarity of 0.5; that is the main error in the template eval.
- Enum tracking stops after 64 distinct values, and an enum is at most 20 values.
- The diff compares two samples; it has no notion of time windows, seasonality or expected changes. Feed it comparable samples (same service, similar size).
- The Vector and Logstash snippets are generated text built from format names and inferred types. They were not run against Vector or Logstash in this project.
- Redaction is pattern based and will miss secrets that look like ordinary words.
- Single process, single thread; roughly 10,000 to 15,000 JSON lines per second on a desktop CPU in testing.

## Synthetic data note

Everything in this repository (examples, tests, eval, screenshots) is generated by `synth.py`. IP addresses come only from the documentation ranges 192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24 and 2001:db8::/32, and domains only from example.com and example.test. No real logs were used.

## Development

```bash
python -m pip install -e ".[dev]"
python -m ruff check .
python -m pytest -q
```

CI runs ruff and pytest on Ubuntu and Windows with Python 3.11 and 3.14.

## Related projects

- [logsieve](https://github.com/chasebuilds/logsieve): log template mining and anomaly scoring
- [syslog-lint](https://github.com/chasebuilds/syslog-lint): rsyslog, syslog-ng and journald config auditor

## License

MIT, see [LICENSE](LICENSE).
