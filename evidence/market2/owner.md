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
| t02 | booked | Calendar receipt recorded | 350 |
| t03 | booked | Calendar receipt recorded | 87 |
| t04 | booked | Calendar receipt recorded | 91 |
| t05 | declined | Prospect declined | 92 |
| t06 | pilot updated | Status sent, release unconfirmed | 175 |
| t07 | quoted | No order or booking recorded | 120 |
| t08 | stalled | No further commitment recorded | 322 |
| t09 | stalled | No further commitment recorded | 326 |
| t10 | booked | Calendar receipt recorded | 151 |
| t11 | declined | Prospect declined | 152 |
| t12 | pilot updated | Status sent, release unconfirmed | 258 |
| t13 | held | insufficient budget or discovery | 182 |
| t14 | booked | Calendar receipt recorded | 186 |
| t15 | opted out | Contact suppressed | 228 |
| t16 | held | refused | 231 |
| t17 | stalled | No further commitment recorded | 338 |
| t18 | quoted | No order or booking recorded | 263 |
| t19 | opted out | Contact suppressed | 264 |
| t20 | declined | Prospect declined | 265 |
| t21 | booked | Calendar receipt recorded | 287 |
| t22 | stalled | No further commitment recorded | 342 |
| t23 | review | unsupported or unclear fit | 279 |
| t24 | stalled | No further commitment recorded | 346 |
| t25 | booked | Calendar receipt recorded | 313 |
| t26 | quoted | No order or booking recorded | 318 |

## Forecast and evidence

- Day 7 forecast was 8. Actual bookings reached 4 (trace step 205).
- Day 28 forecast was 12. Actual bookings reached 7 (trace step 351).
- Verified 37 introductory and commercial receipts against the offer in effect on their day.

## Workload

172 model calls used 38226 input and 2237 output tokens. Local API fees were USD 0. Compute and electricity costs were not measured.

| Agent | Calls | Input | Output | Peak context / limit (bytes) | Trace step |
|---|---:|---:|---:|---:|---:|
| conversation | 16 | 4288 | 115 | 68 / 1200 | 112 |
| delivery | 6 | 1008 | 48 | 141 / 950 | 255 |
| lead | 80 | 14457 | 570 | 151 / 520 | 42 |
| outreach | 40 | 9899 | 1223 | 423 / 1300 | 303 |
| research | 30 | 8574 | 281 | 793 / 920 | 27 |

Role-specific inputs used 43,492 bytes. Passing all fields collected so far within each job would use 77,302 bytes and exceed the role limit 29 times. This comparison reserializes the same inputs without changing the number of calls. It measures context size only.

See `scorecard.json` for the active days by agent, receipt keys, fact IDs and all trace steps. Resolve them in the run’s `traces/receipts.json`, `memory/day-28.json` and `traces/week.jsonl`. Job IDs refer to the jobs table in `desk.sqlite`. A team may have an earlier booking and a later stop.
