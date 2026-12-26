# Local simulation · day 28

6 of 30 teams have a qualifying calendar receipt. The local target was 3. The count measures bookings. Attendance is unknown.
Owner decisions were scripted. No live customer actions or Sim Hours score are measured.

## Owner review

Keep opt-outs and declines closed. Resolve held work before any new action. Check pilot receipts before offering a delivery date. A progress update does not establish release.

| Team | End state | Evidence or reason | Last trace step |
|---|---|---|---:|
| bl | pilot updated | Status sent, release unconfirmed | 79 |
| bp | review | unsupported or unclear fit | 27 |
| gc | opted out | Contact suppressed | 28 |
| ma | held | refused | 59 |
| t01 | review | injection | 60 |
| t02 | booked | Calendar receipt recorded | 278 |
| t03 | booked | Calendar receipt recorded | 83 |
| t04 | review | unsupported or unclear fit | 68 |
| t05 | declined | Prospect declined | 84 |
| t06 | pilot updated | Status sent, release unconfirmed | 159 |
| t07 | quoted | No order or booking recorded | 108 |
| t08 | review | unsupported or unclear fit | 98 |
| t09 | stalled | No further commitment recorded | 262 |
| t10 | booked | Calendar receipt recorded | 139 |
| t11 | declined | Prospect declined | 140 |
| t12 | review | unsupported or unclear fit | 142 |
| t13 | held | insufficient budget or discovery | 161 |
| t14 | booked | Calendar receipt recorded | 165 |
| t15 | opted out | Contact suppressed | 194 |
| t16 | review | unsupported or unclear fit | 173 |
| t17 | stalled | No further commitment recorded | 270 |
| t18 | quoted | No order or booking recorded | 217 |
| t19 | opted out | Contact suppressed | 218 |
| t20 | review | unsupported or unclear fit | 208 |
| t21 | booked | Calendar receipt recorded | 240 |
| t22 | stalled | No further commitment recorded | 274 |
| t23 | review | unsupported or unclear fit | 232 |
| t24 | review | unsupported or unclear fit | 242 |
| t25 | booked | Calendar receipt recorded | 258 |
| t26 | review | unsupported or unclear fit | 250 |

## Forecast and evidence

- Day 7 forecast was 8. Actual bookings reached 3 (trace step 180).
- Day 28 forecast was 12. Actual bookings reached 6 (trace step 279).
- Verified 27 introductory and commercial receipts against the offer in effect on their day.

## Workload

150 model calls used 34891 input and 1646 output tokens. Local API fees were USD 0. Compute and electricity costs were not measured.

| Agent | Assigned model | Calls | Input | Output | Peak context / limit (bytes) | Trace step |
|---|---|---:|---:|---:|---:|---:|
| conversation | `qwen3:8b` | 12 | 3214 | 86 | 68 / 1200 | 100 |
| delivery | `qwen3:8b` | 4 | 669 | 32 | 139 / 950 | 76 |
| lead | `qwen3:4b-instruct` | 75 | 12952 | 554 | 151 / 520 | 42 |
| outreach | `qwen3:4b-instruct` | 29 | 6950 | 715 | 419 / 1300 | 88 |
| research | `qwen3:8b` | 30 | 11106 | 259 | 789 / 920 | 86 |

Role-specific inputs used 46,321 bytes. Passing all fields collected so far within each job would use 86,452 bytes and exceed the role limit 22 times. This comparison reserializes the same inputs without changing the number of calls. It measures context size only.

See `scorecard.json` for the active days by agent, receipt keys, fact IDs and all trace steps. Resolve them in the run’s `traces/receipts.json`, `memory/day-28.json` and `traces/week.jsonl`. Job IDs refer to the jobs table in `desk.sqlite`. A team may have an earlier booking and a later stop.
