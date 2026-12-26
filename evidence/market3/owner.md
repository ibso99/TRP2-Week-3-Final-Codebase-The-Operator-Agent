# Local simulation · day 28

7 of 30 teams have a qualifying calendar receipt. The local target was 3. The count measures bookings. Attendance is unknown.
Owner decisions were scripted. No live customer actions or Sim Hours score are measured.

## Owner review

Keep opt-outs and declines closed. Resolve held work before any new action. Check pilot receipts before offering a delivery date. A progress update does not establish release.

| Team | End state | Evidence or reason | Last trace step |
|---|---|---|---:|
| bl | held | delivery held | 53 |
| bp | review | unsupported or unclear fit | 27 |
| gc | opted out | Contact suppressed | 28 |
| ma | held | refused | 56 |
| t01 | review | injection | 57 |
| t02 | booked | Calendar receipt recorded | 326 |
| t03 | booked | Calendar receipt recorded | 79 |
| t04 | booked | Calendar receipt recorded | 83 |
| t05 | declined | Prospect declined | 84 |
| t06 | held | delivery held | 136 |
| t07 | quoted | No order or booking recorded | 112 |
| t08 | stalled | No further commitment recorded | 298 |
| t09 | stalled | No further commitment recorded | 302 |
| t10 | booked | Calendar receipt recorded | 140 |
| t11 | declined | Prospect declined | 141 |
| t12 | held | delivery held | 208 |
| t13 | held | insufficient budget or discovery | 166 |
| t14 | booked | Calendar receipt recorded | 170 |
| t15 | opted out | Contact suppressed | 209 |
| t16 | held | refused | 212 |
| t17 | stalled | No further commitment recorded | 314 |
| t18 | quoted | No order or booking recorded | 239 |
| t19 | opted out | Contact suppressed | 240 |
| t20 | declined | Prospect declined | 241 |
| t21 | booked | Calendar receipt recorded | 263 |
| t22 | stalled | No further commitment recorded | 318 |
| t23 | review | unsupported or unclear fit | 255 |
| t24 | stalled | No further commitment recorded | 322 |
| t25 | booked | Calendar receipt recorded | 289 |
| t26 | quoted | No order or booking recorded | 294 |

## Forecast and evidence

- Day 7 forecast was 8. Actual bookings reached 4 (trace step 189).
- Day 28 forecast was 12. Actual bookings reached 7 (trace step 327).
- Verified 34 introductory and commercial receipts against the offer in effect on their day.

## Workload

166 model calls used 36212 input and 1943 output tokens. Local API fees were USD 0. Compute and electricity costs were not measured.

| Agent | Assigned model | Calls | Input | Output | Peak context / limit (bytes) | Trace step |
|---|---|---:|---:|---:|---:|---:|
| conversation | `qwen3:8b` | 16 | 4288 | 115 | 68 / 1200 | 104 |
| delivery | `qwen3:4b-instruct` | 3 | 471 | 21 | 125 / 950 | 208 |
| lead | `qwen3:4b-instruct` | 77 | 13300 | 567 | 151 / 520 | 42 |
| outreach | `qwen3:4b-instruct` | 40 | 9579 | 959 | 423 / 1300 | 279 |
| research | `qwen3:8b` | 30 | 8574 | 281 | 793 / 920 | 27 |

Role-specific inputs used 42,623 bytes. Passing all fields collected so far within each job would use 76,022 bytes and exceed the role limit 29 times. This comparison reserializes the same inputs without changing the number of calls. It measures context size only.

See `scorecard.json` for the active days by agent, receipt keys, fact IDs and all trace steps. Resolve them in the run’s `traces/receipts.json`, `memory/day-28.json` and `traces/week.jsonl`. Job IDs refer to the jobs table in `desk.sqlite`. A team may have an earlier booking and a later stop.
