# Handover: streamlined people & profile, and Splitwise (2026-12-20)

Implements `.skills/DESIGN_PEOPLE_SPLITWISE.md` (all four phases). Branch `feat/people-splitwise` (from `origin/main` @ `08fe2c5`). Local and **not committed**; built for the owner's review. Owner's answers: memory `people-splitwise-decisions-20261220`.

The uncommitted `backend/app/cli.py` (`link-google`) and `supabase_admin.py` (`set_email`) changes are the owner's own earlier work. They came along when the branch was switched and were not touched.

## 1. What changed for people

| Before | Now |
|---|---|
| An inline "Add a person" field **and** an "Add friend" button on People | One **Add someone** box: a name saves a placeholder; an email or @id asks them to be friends |
| A friend accept always made a new entry, so you had two "Maya"s until a second invite was accepted | A request can carry your placeholder (`person_id`). **One accept** makes you friends and shares those bills. The receiver can also name *their* placeholder for you (Mailbox: "It's your 'George' on 4 bills", ticked by default) |
| The person sheet said "Add Maya as a friend first" | "Maya's email or @id → Ask Maya" sends the bundled request from there |
| The bill picker only made placeholders | Typing an email or @id there asks them and ticks them on the bill at once ("They're on this bill now; it's shared with them once they say yes") |
| Group editor: existing people only | "Add someone new" inside the editor |
| Adding someone at the table meant typing their email and then waiting | **Friend link + QR** (`/f/<token>`, Account → Profile, and inside Add someone). Opening it signed in → "Add George" → friends now. Reset in Account |
| Account: Password shown to everyone; identity split across two sections | **Profile** first (name, @id, email, findable, friend link), then **Connected apps**, then **Sign-in** (Password only for legacy username accounts) |
| "Clear saved people" always under the list | Behind **Manage** |

### Matching names (used for every suggestion)

`same_person` (backend `services/friends.py`, web `samePerson` in `features/people/addSomeone.ts`): names match when they are equal, or when one is only the other's first name ("Ben" ↔ "Ben Lim"). "Maya Lim" ↔ "Maya Tan" **never** match. Anything doubtful is left for a tap.

### One judgement call for the owner to confirm

When someone opens **your** friend link, you aren't there to choose. If exactly one of your placeholders has the **identical full name** (with a surname), it becomes them, sharing its bills, and your Mailbox says "Tomás added you with your friend link, and is your 'Tomás Silva' now". Otherwise you'd get a second "Tomás Silva". If you'd rather this never happens without your tap, it's a 3-line removal in `friends._accept` (the `via == "link"` block).

## 2. Splitwise

**Connect once.** Account → Connected apps → Splitwise → Connect (or the first "Add to Splitwise" on a bill). Splitwise's own page shows which account → Authorize → back to `/connect/splitwise` → the API swaps the code (the secret never leaves the server) → back where you were. The token is stored **Fernet-encrypted** and never returned to the browser.

**Add a finished bill.** Summary → **Add to Splitwise** opens one sheet:
- *Where*: between friends (`group_id: 0`) or one of your Splitwise groups. It's pre-chosen from (a) the group last used for an even group with exactly these people, or (b) a group holding everyone matched.
- *Who's who*: you are automatic. Others are matched by the saved match, then their even account (its own Splitwise connection, or the same email), then a sure name match. Only the unmatched need a tap. "Not on Splitwise: invite by email" is offered, as is "Leave out" for someone who owes nothing.
- Anyone not in the chosen group → "Add them to Ski trip on Splitwise" (ticked).
- Sent **by exact shares**: the payer `paid_share` = total, everyone's `owed_share` = their even total (tax, service and rounding included). The notes list each person's items. It's checked to add up before sending (`core/splitwise_payload.py`).

**After sending (owner decision D1): Splitwise owns that bill.** It leaves Balance/settle-up/Home totals (`bills_with_open_balances`). Paid, "I've paid" and share-link claims answer 409 `in_splitwise`. Share is hidden. The bill shows **In Splitwise** · Open Splitwise · Track in even, and lists say "In Splitwise". An edit makes it "Changed since you sent it · Update Splitwise" (`update_expense`, never a duplicate).

**Fallbacks (owner: "always have a good fallback").**
- No `SPLITWISE_CLIENT_ID`/`SECRET` → `enabled: false` → nothing Splitwise shows anywhere.
- Splitwise down / 429 → 503 "Nothing was sent, and the bill stays in even".
- Token refused → the connection shows "Reconnect", and nothing else changes.
- "Track in even" always works: it can delete the Splitwise copy, and if Splitwise can't be reached, "Track in even only".
- Deleting a bill asks "Also delete it in Splitwise?", with "Delete in even only" if Splitwise is unreachable.
- A Splitwise update refused because the expense was deleted there → "Send as new".
- Sending is blocked while someone's "I've paid" is unanswered, and someone already marked paid in even is called out in the sheet and the notes.

**Privacy.** A public `/privacy` page (linked from Account) covers what the Splitwise API terms require: consent, what's stored, deletion on disconnect, and the "Splitwise may collect usage data" statement. There's no Splitwise logo; the name is used only to describe the integration.

## 3. Schema (migration `0009`)

`friendships.person_id`, `friendships.rename_on_accept`; `profiles.friend_token` (unique); `bills.splitwise_expense_id/_group_id/_version/_sent_at/_sent_by`; `groups.splitwise_group_id`; new `splitwise_connections`, `splitwise_people`, `splitwise_oauth_states` (RLS on, no API-role grants). Round-trip down/up checked.

## 4. Owner actions before production

1. Register the app at https://secure.splitwise.com/apps. Callback: `https://even-split.pages.dev/connect/splitwise`. Register a second app for `http://localhost:5173/connect/splitwise` if you want real local testing.
2. Put `SPLITWISE_CLIENT_ID` and `SPLITWISE_CLIENT_SECRET` (optionally `SPLITWISE_TOKEN_KEY`) in `.env.production.local`. `scripts/provision/render.py` now copies them. Without them the feature stays hidden.
3. Merge the PR, deploy, and migration 0009 runs on start.
4. Optional (your call, D4): email developers@splitwise.com describing even (free, invite-only).
5. Unknown until the first real connect: whether Splitwise tokens expire. Any 401 is handled as "Reconnect".

## 5. Local review

`docker compose -f docker-compose.yml -f <override with SPLITWISE_BACKEND: fake> up -d db api` (or put `SPLITWISE_BACKEND=fake` in `.env`), then `dev-seed`, then `cd web && npm run dev`. The fake Splitwise has you ("George Demo"), friends Maya Tan, Arjun Nair and Ben, and the group "Hotpot crew". Its "sign-in page" returns straight to the app. It's in memory, so an API restart means one Reconnect.

## 6. Checks run

- Backend: **372 passed**, 8 skipped (paid live-LLM), up from 355. New: `tests/test_people_splitwise.py` (17).
- Web: typecheck, lint, **213** unit tests (+7), build, grep gate. `qrcode-generator@2.0.4` (MIT, no dependencies) is added and loads only with the friend-link chunk.
- Playwright: new `e2e/people-splitwise.spec.ts` (desktop + Pixel 5), with screenshots in `.playwright-mcp/ps-*.png`. Full suite with the default limit lifted, as CI does: 41 passed, 1 flake (`shell` Admin link, 22/22 when repeated), 1 skipped. With the local 300/min default limit, a back-to-back desktop+mobile run 429s. CI already sets `RATE_LIMIT_DEFAULT=6000/minute` and now also `SPLITWISE_BACKEND=fake`.
- Also fixed along the way: every `Dialog` used the same `id="dialog-title"`, so pages with several dialogs announced the wrong title. Each now gets its own id.

## 7. Not done / follow-ups

- Attaching the receipt photo to the Splitwise expense (design §5.2, best-effort) isn't built. Splitwise's multipart `receipt` upload would go in `HttpSplitwise.create_expense`.
- Import people or whole groups *from* Splitwise into People (design §5.4): the plan endpoint already returns friends and groups.
- Payments already recorded in even aren't copied to Splitwise as Splitwise payments (that's undocumented in their API). The sheet and notes say who already paid.
- The Splitwise friends/groups cache is in memory (5 min, single instance), like presence.
- Local e2e runs keep adding "E2E …" bills to the dev database (an existing pattern). Enough of them push the seeded "Saturday hotpot" off Home's recent list.
