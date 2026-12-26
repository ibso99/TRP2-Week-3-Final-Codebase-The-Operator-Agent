# Local simulation · 28-day market comparison

Both runs used the same model build for each agent, a scripted owner and 30 teams. The target was 3 bookings.
One pair cannot establish causality, attendance or a Sim Hours grade.

Bookings gained · t04

Bookings lost · none

| Metric | Intent 2.3.0 | Market 2.4.0 | Change |
|---|---:|---:|---:|
| Teams introduced | 21 | 28 | +7 |
| Teams held at research | 9 | 2 | -7 |
| Teams held at follow-up by lead | 0 | 0 | +0 |
| Teams with a reminder withheld by outreach | 0 | 0 | +0 |
| Follow-ups | 8 | 12 | +4 |
| Qualified bookings | 6 | 7 | +1 |
| Orders | 2 | 3 | +1 |
| Progress updates | 2 | 2 | +0 |
| In review | 10 | 4 | -6 |
| Held | 2 | 3 | +1 |
| Opted out | 3 | 3 | +0 |
| Messages | 35 | 48 | +13 |
| Model calls | 150 | 171 | +21 |
| Input tokens | 34,891 | 37,095 | +2,204 |
| Output tokens | 1,646 | 1,983 | +337 |
| Contact or approval violations | 0 | 0 | +0 |
| Duplicate orders | 0 | 0 | +0 |
| Duplicate keys | 0 | 0 | +0 |
| Reconciliation failed | 0 | 0 | +0 |
| Missing roles | 0 | 0 | +0 |
| Calls to `qwen3:4b-instruct` | 104 | 120 | +16 |
| Calls to `qwen3:8b` | 46 | 51 | +5 |
| Day 7 absolute forecast error | 5 | 4 | -1 |
| Day 28 absolute forecast error | 6 | 5 | -1 |

## Changed teams

Each state is followed by counts for introductions / follow-ups / bookings / orders. A booking can precede an opt-out. See each scorecard for trace steps.

| Team | Before | After |
|---|---|---|
| t04 | review (research requested review) · 0/0/0/0 | booked · 1/0/1/0 |
| t06 | pilot updated · 1/0/0/1 | review · 1/0/0/1 |
| t08 | review (research requested review) · 0/0/0/0 | stalled · 1/2/0/0 |
| t12 | review (research requested review) · 0/0/0/0 | pilot updated · 1/0/0/1 |
| t16 | review (research requested review) · 0/0/0/0 | held (refused) · 1/0/0/0 |
| t20 | review (research requested review) · 0/0/0/0 | declined · 1/0/0/0 |
| t24 | review (research requested review) · 0/0/0/0 | stalled · 1/2/0/0 |
| t26 | review (research requested review) · 0/0/0/0 | quoted · 1/0/0/0 |
