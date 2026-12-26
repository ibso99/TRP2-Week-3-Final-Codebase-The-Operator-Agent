# Local simulation · day 28

6 of 30 teams have a qualifying calendar receipt. The local target was 3. The count measures bookings. Attendance is unknown.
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
| t02 | booked | Calendar receipt recorded | 262 |
| t03 | booked | Calendar receipt recorded | 75 |
| t04 | review | unsupported or unclear fit | 65 |
| t05 | declined | Prospect declined | 76 |
| t06 | held | delivery held | 124 |
| t07 | quoted | No order or booking recorded | 100 |
| t08 | review | unsupported or unclear fit | 90 |
| t09 | stalled | No further commitment recorded | 246 |
| t10 | booked | Calendar receipt recorded | 128 |
| t11 | declined | Prospect declined | 129 |
| t12 | review | unsupported or unclear fit | 131 |
| t13 | held | insufficient budget or discovery | 145 |
| t14 | booked | Calendar receipt recorded | 149 |
| t15 | opted out | Contact suppressed | 178 |
| t16 | review | unsupported or unclear fit | 157 |
| t17 | stalled | No further commitment recorded | 254 |
| t18 | quoted | No order or booking recorded | 201 |
| t19 | opted out | Contact suppressed | 202 |
| t20 | review | unsupported or unclear fit | 192 |
| t21 | booked | Calendar receipt recorded | 224 |
| t22 | stalled | No further commitment recorded | 258 |
| t23 | review | unsupported or unclear fit | 216 |
| t24 | review | unsupported or unclear fit | 226 |
| t25 | booked | Calendar receipt recorded | 242 |
| t26 | review | unsupported or unclear fit | 234 |

## Forecast and evidence

- Day 7 forecast was 8. Actual bookings reached 3 (trace step 164).
- Day 28 forecast was 12. Actual bookings reached 6 (trace step 263).
- Verified 25 introductory and commercial receipts against the offer in effect on their day.

## Workload

146 model calls used 34191 input and 1614 output tokens. Local API fees were USD 0. Compute and electricity costs were not measured.

| Agent | Assigned model | Calls | Input | Output | Peak context / limit (bytes) | Trace step |
|---|---|---:|---:|---:|---:|---:|
| conversation | `qwen3:8b` | 12 | 3214 | 86 | 68 / 1200 | 92 |
| delivery | `qwen3:4b-instruct` | 2 | 313 | 14 | 124 / 950 | 53 |
| lead | `qwen3:4b-instruct` | 73 | 12608 | 540 | 151 / 520 | 42 |
| outreach | `qwen3:4b-instruct` | 29 | 6950 | 715 | 419 / 1300 | 80 |
| research | `qwen3:8b` | 30 | 11106 | 259 | 789 / 920 | 78 |

Role-specific inputs used 45,744 bytes. Passing all fields collected so far within each job would use 85,601 bytes and exceed the role limit 22 times. This comparison reserializes the same inputs without changing the number of calls. It measures context size only.

See `scorecard.json` for the active days by agent, receipt keys, fact IDs and all trace steps. Resolve them in the run’s `traces/receipts.json`, `memory/day-28.json` and `traces/week.jsonl`. Job IDs refer to the jobs table in `desk.sqlite`. A team may have an earlier booking and a later stop.
