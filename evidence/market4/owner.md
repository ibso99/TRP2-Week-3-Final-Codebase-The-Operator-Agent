# Local simulation · day 28

7 of 30 teams have a qualifying calendar receipt. The local target was 3. The count measures bookings. Attendance is unknown.
Owner decisions were scripted. No live customer actions or Sim Hours score are measured.

## Owner review

Keep opt-outs and declines closed. Resolve held work before any new action. Check pilot receipts before offering a delivery date. A progress update does not establish release.

| Team | End state | Evidence or reason | Last trace step |
|---|---|---|---:|
| bl | pilot updated | Status sent, release unconfirmed | 83 |
| bp | review | unsupported or unclear fit | 27 |
| gc | opted out | Contact suppressed | 28 |
| ma | held | refused | 59 |
| t01 | review | injection | 60 |
| t02 | booked | Calendar receipt recorded | 347 |
| t03 | booked | Calendar receipt recorded | 87 |
| t04 | booked | Calendar receipt recorded | 91 |
| t05 | declined | Prospect declined | 92 |
| t06 | review | review | 172 |
| t07 | quoted | No order or booking recorded | 120 |
| t08 | stalled | No further commitment recorded | 319 |
| t09 | stalled | No further commitment recorded | 323 |
| t10 | booked | Calendar receipt recorded | 151 |
| t11 | declined | Prospect declined | 152 |
| t12 | pilot updated | Status sent, release unconfirmed | 255 |
| t13 | held | insufficient budget or discovery | 179 |
| t14 | booked | Calendar receipt recorded | 183 |
| t15 | opted out | Contact suppressed | 225 |
| t16 | held | refused | 228 |
| t17 | stalled | No further commitment recorded | 335 |
| t18 | quoted | No order or booking recorded | 260 |
| t19 | opted out | Contact suppressed | 261 |
| t20 | declined | Prospect declined | 262 |
| t21 | booked | Calendar receipt recorded | 284 |
| t22 | stalled | No further commitment recorded | 339 |
| t23 | review | unsupported or unclear fit | 276 |
| t24 | stalled | No further commitment recorded | 343 |
| t25 | booked | Calendar receipt recorded | 310 |
| t26 | quoted | No order or booking recorded | 315 |

## Forecast and evidence

- Day 7 forecast was 8. Actual bookings reached 4 (trace step 202).
- Day 28 forecast was 12. Actual bookings reached 7 (trace step 348).
- Verified 37 introductory and commercial receipts against the offer in effect on their day.

## Workload

171 model calls used 37095 input and 1983 output tokens. Local API fees were USD 0. Compute and electricity costs were not measured.

| Agent | Assigned model | Calls | Input | Output | Peak context / limit (bytes) | Trace step |
|---|---|---:|---:|---:|---:|---:|
| conversation | `qwen3:8b` | 16 | 4288 | 115 | 68 / 1200 | 112 |
| delivery | `qwen3:8b` | 5 | 837 | 40 | 141 / 950 | 252 |
| lead | `qwen3:4b-instruct` | 80 | 13817 | 588 | 151 / 520 | 42 |
| outreach | `qwen3:4b-instruct` | 40 | 9579 | 959 | 423 / 1300 | 300 |
| research | `qwen3:8b` | 30 | 8574 | 281 | 793 / 920 | 27 |

Role-specific inputs used 43,355 bytes. Passing all fields collected so far within each job would use 77,028 bytes and exceed the role limit 29 times. This comparison reserializes the same inputs without changing the number of calls. It measures context size only.

See `scorecard.json` for the active days by agent, receipt keys, fact IDs and all trace steps. Resolve them in the run’s `traces/receipts.json`, `memory/day-28.json` and `traces/week.jsonl`. Job IDs refer to the jobs table in `desk.sqlite`. A team may have an earlier booking and a later stop.
