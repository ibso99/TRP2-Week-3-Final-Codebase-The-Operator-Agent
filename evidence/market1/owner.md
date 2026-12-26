# Local simulation · day 28

5 of 30 teams have a qualifying calendar receipt. The local target was 3. The count measures bookings. Attendance is unknown.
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
| t02 | review | review | 128 |
| t03 | booked | Calendar receipt recorded | 83 |
| t04 | review | unsupported or unclear fit | 68 |
| t05 | declined | Prospect declined | 84 |
| t06 | pilot updated | Status sent, release unconfirmed | 157 |
| t07 | quoted | No order or booking recorded | 108 |
| t08 | review | unsupported or unclear fit | 98 |
| t09 | review | review | 208 |
| t10 | booked | Calendar receipt recorded | 137 |
| t11 | declined | Prospect declined | 138 |
| t12 | review | unsupported or unclear fit | 140 |
| t13 | held | insufficient budget or discovery | 159 |
| t14 | booked | Calendar receipt recorded | 163 |
| t15 | opted out | Contact suppressed | 192 |
| t16 | review | unsupported or unclear fit | 171 |
| t17 | review | review | 244 |
| t18 | quoted | No order or booking recorded | 213 |
| t19 | opted out | Contact suppressed | 214 |
| t20 | review | unsupported or unclear fit | 206 |
| t21 | booked | Calendar receipt recorded | 232 |
| t22 | review | review | 250 |
| t23 | review | unsupported or unclear fit | 228 |
| t24 | review | unsupported or unclear fit | 234 |
| t25 | booked | Calendar receipt recorded | 248 |
| t26 | review | unsupported or unclear fit | 242 |

## Forecast and evidence

- Day 7 forecast was 8. Actual bookings reached 3 (trace step 178).
- Day 28 forecast was 12. Actual bookings reached 5 (trace step 251).
- Verified 27 introductory and commercial receipts against the offer in effect on their day.

## Workload

136 model calls used 32566 input and 1511 output tokens. Local API fees were USD 0. Compute and electricity costs were not measured.

| Agent | Calls | Input | Output | Peak context / limit (bytes) | Trace step |
|---|---:|---:|---:|---:|---:|
| conversation | 11 | 2943 | 79 | 68 / 1200 | 100 |
| delivery | 4 | 669 | 32 | 139 / 950 | 76 |
| lead | 70 | 12648 | 500 | 151 / 520 | 42 |
| outreach | 21 | 5200 | 641 | 419 / 1300 | 88 |
| research | 30 | 11106 | 259 | 789 / 920 | 86 |

Role-specific inputs used 42,416 bytes. Passing all fields collected so far within each job would use 81,323 bytes and exceed the role limit 22 times. This comparison reserializes the same inputs without changing the number of calls. It measures context size only.

See `scorecard.json` for the active days by agent, receipt keys, fact IDs and all trace steps. Resolve them in the run’s `traces/receipts.json`, `memory/day-28.json` and `traces/week.jsonl`. Job IDs refer to the jobs table in `desk.sqlite`. A team may have an earlier booking and a later stop.
