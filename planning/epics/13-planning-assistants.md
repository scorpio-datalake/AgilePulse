# Epic 13 — Planning assistants

Status: done

The work-item page is [epic 13.1](13.1-work-item.md). It is a separate file.

## Outcome

Optional helpers draft planning inputs a person can accept or ignore. Accepted drafts are normal records. The evidence log from epic 10 shows an agent as the actor.

## Why this epic is separate

Useful drafts show up only after the records exist: dependencies across teams, a split of an initiative into features, suggested priority inputs, a risk state drawn from a promoted learning, and a warning when work in progress crosses a limit. Building the helpers first would invent the delivery process inside a prompt.

Shops that already have Cursor, Claude, or another tool do not need these helpers. They push proposals in and take stories out through epic 19. This epic is only for a later, in-product helper. It is not the plugin seam.

Each helper is a client of the local API. None of them get a private write path. A helper does not approve Define, complete Check, or decide Ship.

## In scope

- A dependency draft across teams, which a person confirms before it is saved.
- A draft split of an initiative into features and platform items.
- Suggested priority inputs, stored only after a person accepts them.
- A risk-state suggestion that reads promoted learnings, not raw team retros.
- A warning when work in progress crosses a limit the team set.
- Accepted drafts are written through the SQLAlchemy models from epic 08. Request bodies are Pydantic models. A helper has no private write path.

## Out of scope

- An agent shipping its own work.
- Reading chat tools or mail.
- Hiding agent actions from the evidence log.

## Depends on

- Epic 06
- Epic 08, including the SQLAlchemy models and Pydantic models
- Epic 09
- Epic 10

## Local proof

Each helper can be run against fixture data with a fake model client. A person accepts one draft and rejects one. Only the accepted draft is stored, and the evidence page names the agent.

## Stories

Check a box when that story can be exercised on localhost. Order is the build order. A later story can assume the earlier ones exist.

The helper in these stories is a local function with a fixed name, `planning-assistant`. It does not call a model and it does not open a network connection. A person accepts or rejects each draft. A rejected draft is deleted. An accepted draft is written through the same store methods a person already uses, and the evidence log records actor kind agent and the name `planning-assistant`.

- [x] **13.1 Dependency draft.** On a planning cycle with two teams and a feature, the helper drafts a dependency from one team to the other. Nothing is stored as a dependency until a person accepts it. Rejecting the draft leaves the cycle dependencies unchanged.

  Done when: draft a dependency, reject it, and see it absent from the cycle. Draft one and accept it, and see it on the cycle.

- [x] **13.2 Feature split.** On an initiative, the helper drafts one feature and one platform item. Accepting creates both. Rejecting creates neither.

  Done when: accept a split of an initiative and see both names on the initiative page.

- [x] **13.3 Priority inputs.** On a feature, the helper drafts value, urgency, risk, and size. Those numbers are stored only after a person accepts the draft.

  Done when: accept the draft and read the same numbers on the feature, with `planning-assistant` on the evidence page.

- [x] **13.4 Risk from a promoted learning.** The helper drafts a risk whose text comes from a promoted learning. It does not read a private retro note. Accepting stores the risk on the cycle.

  Done when: the draft contains the promoted statement and does not contain the private retro text. After accept, the cycle lists the risk.

- [x] **13.5 Work-in-progress warning.** The helper drafts a warning when a team's stories in Build reach the limit that team set. Inside the limit, it refuses to draft. Accepting writes an evidence row on a story that is in Build. It does not move the story.

  Done when: with one story in Build and a limit of 1, read the warning. Accept it and see `planning-assistant` on that story's evidence page.

- [x] **13.6 Assistant test.** An automated test boots the app against a temporary SQLite file, signs in through the test client, and walks one accepted draft and one rejected draft. Only the accepted draft is stored, and the evidence page names the agent. It does not open a browser and it does not call a network service.

  Done when: the suite passes that test on a clean machine with only the local process and a temp file.
