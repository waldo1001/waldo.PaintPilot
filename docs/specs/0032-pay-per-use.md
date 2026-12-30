---
issue: 32
title: Use the chat without a subscription, and see what it costs
status: draft
approved:
depends: [31]
---

# 0032 Use the chat without a subscription, and see what it costs

## 1. Why

Many hobbyists have no Claude subscription and paint one model a month. Anthropic also sells use by the amount, through its Console. Claude Code can sign in there itself, so
**no key has to pass through PaintPilot** and D4 can stay. What such a user does need is to see what a message costs, and a limit.

## 2. Scope

**In:** a second way to sign in, the cost of each message, a limit per message, and a warning when a key in the environment decides who pays.
**Out:** a field for an API key; keeping keys; Amazon, Google or other providers; a limit per month (the Console has one); costs of a subscription; other AI programs.

## 3. Safety

- Change or delete a file? No.
- Network or address? No.
- New reach? One more fixed command for the terminal of spec 0031.
- Dependency? No.
- Stored format? The settings in the data folder get a limit. Not there: the default.
- **Money:** a message can cost money. The limit is on from the start for who pays by use.

## 4. Verified

| Fact | Evidence |
|---|---|
| `claude auth login --console` signs in for "API usage billing"; `--claudeai` for a subscription, the default | `claude auth login --help`, 2.1.356 |
| With `-p`, an `ANTHROPIC_API_KEY` in the environment is always used, also when there is a subscription | https://code.claude.com/docs/en/authentication, read 2026-12-29 |
| PaintPilot passes its whole environment on to Claude Code | `Claude.start` in `chat.py` |
| The result has `total_cost_usd`, an estimate that "can differ from your actual bill". With `--resume` it is the total of the conversation so far | https://code.claude.com/docs/en/headless, read 2026-12-29 |
| PaintPilot uses `--resume` after the first message | `Claude.start` |
| `--max-budget-usd` is the most to spend, with `-p` only | `claude --help` |
| `claude auth status` has `authMethod`, `apiProvider` and `subscriptionType` | the names of the fields of its answer. Their values were not looked up |

## 5. Contract

**`check.py`.** `pays(claude) -> str`: `"use"`, `"subscription"` or `"unknown"`. `ANTHROPIC_API_KEY` in the environment: `"use"`. Else from `authMethod` and `subscriptionType`; their exact
values have to be measured before approval. No other field is kept.

**`claude_setup.py`.** `sign_in(claude, how)`, `how` is `"subscription"` (`auth login --claudeai`) or `"use"` (`auth login --console`).

**`chat.py`.** For `"use"`: `--max-budget-usd <limit>`. Every answer that is done gets `"cost"`: `total_cost_usd` minus the total after the previous message of the same conversation, never
below 0; a new conversation starts at 0. `None` for a subscription, or when it is not known. Reaching the limit ends the message with the state `failed` and the text `Stopped: this message
reached your limit of ${limit}. What was painted is still there; "Take this back" removes it.`

**`library.py`.** `limit() -> float` and `set_limit(value)`: 0.10 to 50, default 2.00, in `settings.json`.

**Page.**

- Step 2 of `#setup` in `#needBox` gets two buttons: `I have a Claude subscription` and `I want to pay per use`, with `Pay per use goes through the Anthropic Console. You add credit there first.`
- Under an answer, for who pays by use: `about $0.14`. Below one cent: `less than $0.01`.
- `By hand, colours` gets a line `Most a message may cost: $ [2.00]`, only for who pays by use.
- With `ANTHROPIC_API_KEY` set, once per start in the chat: `Your computer has an Anthropic API key set, so messages are paid with that key, not with a subscription.`

**Docs.** README: the two ways, and a measured cost of three jobs (see 8).

## 6. Acceptance criteria

1. Given he chooses pay per use, then the terminal runs `claude auth login --console`.
2. Given three messages with totals of 0.10, 0.25 and 0.27, then the page shows 0.10, 0.15 and 0.02.
3. Given a subscription, then no cost and no limit are shown, and no limit is passed on.
4. Given the limit is reached, then he sees the text, and his paint is as described there.
5. Given a key in the environment, then the page says who pays, without showing any part of the key.

## 7. Tests

In `tests/test_chat.py` and `tests/test_claude_setup.py`, with a stand-in for Claude Code:

- `test_cost_of_each_message`: criterion 2, and a new conversation after "No conversation found".
- `test_limit_is_passed_on`: the command line, for use and for a subscription.
- `test_stopped_by_the_limit`: the text, and taking the message back.
- `test_key_in_the_environment`: `pays` is `"use"`, and the key is in no answer.
- `test_limits_of_the_limit`: 0.05, 60, a word.
- `test_console_sign_in`: the command.

**Named mutation:** the cost is `total_cost_usd` itself: `test_cost_of_each_message` fails.

## 8. Smoke

With a real Console account and a low credit: "make the belt brown", a colour plan, and a whole model of about 2 million triangles, on Sonnet. Write the cost and time of each in
`docs/TESTED.md` and compare with the bill in the Console.

## 9. Decisions

- No field for a key, D4 stays: proposed by Claude, because Claude Code can do this itself.

**Open, for the maintainer:**

1. A limit of $2.00 per message (recommended until section 8 is measured), another amount, or none?
2. Show an estimate to people with a subscription too? Recommended: no, they do not pay it.

**To find out before approval:** the values of `authMethod` and `subscriptionType` for both ways, what the result looks like when the limit is reached, and whether signing in to the Console
replaces a subscription that the user has in Claude Code for other work. If it does, the window has to say so.

## 10. Left for the maintainer

A Console account with a little credit for section 8.

## 11. Built
