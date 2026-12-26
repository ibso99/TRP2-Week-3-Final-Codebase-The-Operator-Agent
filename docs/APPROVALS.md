# Practise an owner decision

```bash
.venv/bin/python -m forge.graph discount --run terms1
.venv/bin/python -m forge.graph status --run terms1
```

The buyer requests 15% off. When the lead and conversation nodes confirm the request, LangGraph pauses with the full proposed terms, rule, next steps and a ticket. The process exits. If Qwen holds the message for review, there is no ticket and no discount is sent.

For the tutorial refusal exercise, copy only the ticket value into the prompt below, without quotes. Run each line separately. The ticket identifies this exact action within this sandbox.

```bash
printf 'Ticket from status > '
read -r ticket
.venv/bin/python -m forge.graph refuse --run terms1 --ticket "$ticket"
.venv/bin/python -m forge.graph resume --run terms1
```

Refusal closes the proposal. ForgeFlow requires a separate approval to send a new price. It will not automatically send a full-price substitute.

To test a late approval, start another case with a new run name. Review the evidence, copy that case's ticket and run the lines individually.

```bash
.venv/bin/python -m forge.graph discount --run late1
.venv/bin/python -m forge.graph optout --run late1 --team bl
printf 'Ticket for late1 > '
read -r ticket
.venv/bin/python -m forge.graph approve --run late1 --ticket "$ticket"
.venv/bin/python -m forge.graph resume --run late1
```

The expected outcome after the opt-out is `never` under R03, with zero sandbox actions. A ticket for a different run or a second decision on an already resolved proposal will be rejected. A manual calendar pauses at each approval until you decide and resume.

