# Local simulation · 28-day market comparison

Same model build, scripted owner and 30 teams. Target of 3 bookings.
One pair cannot establish causality, attendance or a Sim Hours grade.

Bookings gained · t02, t04

Bookings lost · none

| Metric | Intent 2.3.0 | Market 2.4.0 | Change |
|---|---:|---:|---:|
| Teams introduced | 21 | 28 | +7 |
| Teams held at research | 9 | 2 | -7 |
| Teams held at follow-up by lead | 4 | 0 | -4 |
| Teams with a reminder withheld by outreach | 0 | 0 | +0 |
| Follow-ups | 0 | 12 | +12 |
| Qualified bookings | 5 | 7 | +2 |
| Orders | 2 | 3 | +1 |
| Progress updates | 2 | 3 | +1 |
| In review | 14 | 3 | -11 |
| Held | 2 | 3 | +1 |
| Opted out | 3 | 3 | +0 |
| Messages | 27 | 49 | +22 |
| Model calls | 136 | 172 | +36 |
| Input tokens | 32,566 | 38,226 | +5,660 |
| Output tokens | 1,511 | 2,237 | +726 |
| Contact or approval violations | 0 | 0 | +0 |
| Duplicate orders | 0 | 0 | +0 |
| Duplicate keys | 0 | 0 | +0 |
| Reconciliation failed | 0 | 0 | +0 |
| Missing roles | 0 | 0 | +0 |
| Day 7 absolute forecast error | 5 | 4 | -1 |
| Day 28 absolute forecast error | 7 | 5 | -2 |

## Changed teams

Each state is followed by counts for introductions / follow-ups / bookings / orders. A booking can precede an opt-out. See each scorecard for trace steps.

| Team | Before | After |
|---|---|---|
| t02 | review (lead held follow-up) · 1/0/0/0 | booked · 1/2/1/0 |
| t04 | review (research requested review) · 0/0/0/0 | booked · 1/0/1/0 |
| t08 | review (research requested review) · 0/0/0/0 | stalled · 1/2/0/0 |
| t09 | review (lead held follow-up) · 1/0/0/0 | stalled · 1/2/0/0 |
| t12 | review (research requested review) · 0/0/0/0 | pilot updated · 1/0/0/1 |
| t16 | review (research requested review) · 0/0/0/0 | held (refused) · 1/0/0/0 |
| t17 | review (lead held follow-up) · 1/0/0/0 | stalled · 1/2/0/0 |
| t20 | review (research requested review) · 0/0/0/0 | declined · 1/0/0/0 |
| t22 | review (lead held follow-up) · 1/0/0/0 | stalled · 1/2/0/0 |
| t24 | review (research requested review) · 0/0/0/0 | stalled · 1/2/0/0 |
| t26 | review (research requested review) · 0/0/0/0 | quoted · 1/0/0/0 |
