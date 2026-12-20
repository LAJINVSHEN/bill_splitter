# Design: streamlined people & profile, and Splitwise connect

Status: **decided and built (locally, for review).** Written 2026-12-20 against `main` @ `abc9ac8`. Owner's answers are in §8. The build is described in `.skills/HANDOVER_PEOPLE_SPLITWISE_20261220.md` (branch `feat/people-splitwise`). Import from Splitwise (§5.4) is still to do. No paid API was called. Splitwise facts come from Splitwise's official OpenAPI spec ([github.com/splitwise/api-docs](https://github.com/splitwise/api-docs), rendered at [dev.splitwise.com](https://dev.splitwise.com/)) and the reference SDK in `splitwise_package_for_ref/` (namaggarwal/splitwise 3.0.0).

---

## 1. Summary (the 5-minute version)

- **People today asks too much.** Adding someone who has an account takes two separate requests and two accepts, it leaves a duplicate "Maya" in your list in between, and it happens across four places (People, Add friend, the person sheet, Mailbox). Adding a person is a different control on People, in the bill picker, and in the group editor (where you can't add anyone at all).
- **Fix: one "Add someone" box everywhere.** Type a name and you get a placeholder (as today). Type an email or @id and the friend request is sent from the same box. If you already have a matching placeholder, it rides along in the same request, so one accept does both. Add a personal friend link/QR for "we're at the table together", which needs no waiting at all.
- **Splitwise works, at $0.** It uses OAuth 2 with the authorization code flow, and the user signs in once with the Splitwise account they pick. Expenses can be sent **by exact shares**, so even's itemised, tax- and rounding-exact split lands in Splitwise cent for cent. You can send to one of the user's Splitwise **groups** (`group_id`) or between friends with no group (`group_id: 0`).
- **One real risk is the Splitwise terms.** The Self-Serve API is for non-commercial use, and it forbids apps that "replicate existing Splitwise functionality or compete". even is free, private and invite-only, and an "itemise, then add to Splitwise" tool is complementary. Our own friends and settle-up still overlap with Splitwise, though. Recommendation: build it and email developers@splitwise.com at the same time. We also need a privacy page, which we don't have.

## 2. Review: where people and profile feel heavy

| # | Where | What happens today | Why it hurts |
|---|---|---|---|
| R1 | People (`routes/People.tsx`) | An inline "Add a person" name field **and** an "Add friend" button, side by side | Two ideas ("person" and "friend") for the one thing the user wants: get Maya on my bills |
| R2 | Friend accept (`services/friends.py` `ensure_person`) | Accepting always creates a new linked entry, even when the sender already has a placeholder "Maya" | Two Mayas in People and in the bill picker until a second flow merges them |
| R3 | Placeholder → account (`PersonDialog` + `services/links.py`) | Only possible *after* the friendship is accepted: open the placeholder, choose the friend from a select, "Ask them to take over", then wait for a second accept | Two round trips and two waits for one intention. Most users won't find the person sheet |
| R4 | Bill picker (`features/bill/PeoplePicker.tsx`) | Typing creates a placeholder only. There's no way to add a friend by email mid-bill | You leave the bill to go to People, then come back |
| R5 | Group editor (`features/people/Groups.tsx`) | Lists existing people only | "New group: ski trip" with new people means going to People first |
| R6 | At the table | You have to type the other person's exact email or id, then they accept later | The most common moment (sitting together) has the slowest path |
| R7 | Account (`routes/Account.tsx`) | "Password · Change" is shown to every account | Sign-in is Google-only now, so for Google users this sets up a second sign-in nobody asked for |
| R8 | Account | Your @id and email sit under "Friends" in the right column. Name sits under "Profile and sign-in" | Who you are is split across two sections and two columns |
| R9 | People | "Clear saved people" (danger) is a permanent footer on the main list | A rare, destructive action has the same weight as the list |

**Taps today for "Maya (has an account, I already split 6 bills with 'Maya')"**: Add friend → type email → Send → *(Maya: Mailbox → Accept)* → People → tap old Maya → choose Maya → Ask to take over → *(Maya: Mailbox → Accept)*. That's 7 taps for you, 4 for her, two waits, and a duplicate in between.
**Proposed**: Add someone → type email → "Send · includes Maya on 6 bills" → *(Maya: Accept)*. That's 3 taps for you, 2 for her, one wait, and no duplicate. With the friend link: Maya scans your QR → "Add George" → done, with no wait.

## 3. Streamlined people & profile (proposal)

### 3.1 One "Add someone" box (People, bill picker, group editor)

The one component behaves the same in all three places:

- **A name** (`Ben`) → *Add "Ben"* creates a placeholder and ticks it (as today).
- **An email or @id** (`maya@gmail.com`, `@maya`) → the row reads *Ask maya@gmail.com to be friends*. On send:
  - a placeholder is created straight away under the name typed (or the email's local part), with "asked" beside it. It **can be ticked on this bill now**.
  - the friend request carries that placeholder, so accepting links it. The bill is shared with Maya the moment she accepts.
- **If you already have a placeholder with a similar name** (case- and space-insensitive exact match, or first name only when it's unique), the row offers *Ask maya@… · it's "Maya" on 6 bills* (default) or *as someone new*.
- The privacy rule is unchanged: you get the same "sent" answer whether or not the account exists. If nobody matches, the placeholder just stays a placeholder and the request quietly expires (shown as "asked" for 30 days, then dropped).

People gets one **Add** button that opens this box. The inline name field and the separate "Add friend" button go. "On your bills" suggestions stay under the box.

### 3.2 One request, one accept (backend)

- `POST /friends/requests` takes an optional `person_id` (a placeholder of yours). Stored on the friendship row (`friendships.person_id`, nullable).
- `_accept` links that placeholder (`linked_profile_id = addressee`) **instead of** calling `ensure_person`. That ends the duplicate (R2). The receiver's Mailbox row says *George asked to be friends · 6 bills come with it*, reusing the `LinkInviteRow` wording.
- This keeps the owner's rule "tag a placeholder → accepted friends only": the link is written in the same transaction that accepts the friendship.
- The person sheet's "Is Maya on even?" stays for friends you already have.

### 3.3 Friend link / QR (zero wait, at the table)

- Account → Profile shows **Your friend link** (`even-split.pages.dev/f/<token>`) with Copy and a QR code.
- Opening it signed in → *Add George as a friend?* → **Add** makes you friends right away, because the link's owner already agreed by sharing it. It then offers *Is George one of your people?* with one-tap picks from your placeholders, which links one with no second accept.
- Signed out → sign in, then back to the link (the same `NEXT_KEY` path the share links use).
- **Reset link** in Account voids the old token (an HMAC with a per-profile nonce, like share links).
- It respects blocks. It doesn't respect `discoverable: false`, because sharing the link is consent.

### 3.4 Account becomes "you"

Top section **Profile**: avatar, name (editable), @id, email, friend link + QR, "Friends can find me". Then **Money**, **Saved rates**, **Connected apps** (Splitwise, §4), and **Sign-in** (sign out; Password only for legacy username accounts, i.e. `email` ending in `@{authEmailDomain}`) (R7, R8).

### 3.5 Smaller fixes

- The group editor embeds the same "Add someone" box (R5).
- "Clear saved people" moves behind a quiet **Manage** link at the end of the list (R9). The safety rules stay exactly as decided (on-bill people are never deleted, archive instead).
- A placeholder you asked about shows *asked Maya* in the picker too, so you know it will become shared.

## 4. Splitwise: what the API gives us

### 4.1 Facts (from the official spec)

| Topic | Fact |
|---|---|
| Auth | "OAuth 2 with the authorization code flow". Register at `secure.splitwise.com/apps` for a key and secret. Authorize `https://secure.splitwise.com/oauth/authorize`, token `https://secure.splitwise.com/oauth/token` (the SDK posts `client_id, client_secret, grant_type=authorization_code, code, redirect_uri`). No scopes. A personal **API key** also exists for prototyping your own account. |
| Token life | **Not documented.** The OAuth 1 docs say tokens are "valid forever unless removed". Plan: store the token, handle `refresh_token`/`expires_in` if the response has them, and treat any 401 as "Reconnect Splitwise". |
| Base | `https://secure.splitwise.com/api/v3.0/`, Bearer token |
| Create expense | `POST create_expense`. Either `split_equally: true` (**needs a group, and the payer is forced to be the signed-in user**) or **by shares**: `cost`, `description`, `group_id` (**`0` = no group**), `currency_code`, `date`, `details` (notes), `category_id`, and per person `users__{i}__user_id` **or** `users__{i}__email + first_name + last_name`, each with `paid_share` and `owed_share` (2-dp strings). The SDK can also attach a `receipt` image (multipart). |
| Success | **200 doesn't mean success.** It succeeded only if `errors` is empty (`success: true` for group membership calls). |
| Edit/delete | `update_expense/{id}`, `delete_expense/{id}`, `undelete_expense/{id}` |
| Groups | `get_groups` (each has `members` with balances, `original_debts`, `simplified_debts`, `simplify_by_default`). Non-group expenses appear as group id `0`. `create_group` (name, type, users). `add_user_to_group` (by `user_id`, or first/last name + email). |
| Friends | `get_friends`, `create_friend` (by email; first name needed if they're new to Splitwise) |
| Currencies | `get_currencies`. `currency_code` must be in that list |
| Rate limits | Not published, "fairly lenient". On 429, back off and retry |

### 4.2 Terms that shape the design

- *"Not intended for commercial use … may not be used in connection with any fee-based service."* even is free, so we're fine.
- *"May not … create an application that replicates existing Splitwise functionality or competes with Splitwise."* **This is the risk.** Mitigations: describe even as a receipt itemiser that sends to Splitwise; don't market it against Splitwise; email developers@splitwise.com describing the use (free, invite-only, about N users).
- *"Splitwise may limit … the maximum number of Splitwise users that may connect your Application."* Our volume is tiny.
- **We need a privacy policy**, and it must say Splitwise may collect usage data about our app. We have none today, so this is a new `/privacy` page.
- **No Splitwise logo or trade dress.** We may use the name only to describe the integration ("Add to Splitwise" in text) and must use our own icon set.
- Users can ask us to delete their Splitwise data. Disconnect deletes the token and all the mapping.
- End-user **explicit consent** before processing. The connect screen says what we read and write.

## 5. Integration design

### 5.1 Connect, once

1. Account → Connected apps → **Splitwise · Connect**. It's also offered in context the first time you tap *Add to Splitwise* on a bill.
2. Our API mints `state` (HMAC with user id, nonce, `next`, expiry 10 min; nonce single-use) and returns the authorize URL. The browser goes there with a full-page redirect.
3. Splitwise shows **the account the user is signed in with** (or its own sign-in, including Google). The user taps **Authorize**. This is the "select your account" moment, and it's Splitwise's own screen.
4. Splitwise redirects to **our web route** `/connect/splitwise?code&state`. The page shows the even loader with "Connecting to Splitwise…", which covers a Render cold start. It POSTs `code, state` to `POST /me/splitwise/connect`.
5. The API exchanges the code (the secret stays on the server), calls `get_current_user`, stores the token **encrypted** (Fernet, new env `SPLITWISE_TOKEN_KEY`), and returns `{name, email}`.
6. The browser returns to `next`. Toast: *Connected to Splitwise as George P.* If it came from a bill, the send sheet opens.

Status row: *Splitwise · George P. (george@…) · Disconnect*. A 401 at any point turns the row into *Reconnect* and the send sheet says the same.

### 5.2 Add a finished bill to Splitwise

On **Summary**, next to Share: **Add to Splitwise**. It opens one sheet with three parts:

1. **Where**: *Between friends* or one of your Splitwise groups. Groups are listed by recent activity, and pre-chosen when the bill came from an even group linked to one (§5.4) or when one group holds everyone on the bill.
2. **Who's who**: every bill person against a Splitwise person. *You* is matched automatically. Others are matched by (a) the mapping you saved last time, (b) email when they're an even account, (c) an exact name match among that group's members or your friends. **Only unmatched rows ask for a tap.** A person not on Splitwise can be *Invited by email* (first name + email; the line "Splitwise will email them" is shown), or left out only if they owe nothing.
3. **Check**: *George paid S$84.20 · Maya owes S$31.10 · Ben owes S$27.30*, the exact cents from `GET /bills/{id}/split`.

**Add to Splitwise** sends one by-shares expense:

- `cost` = grand total. The payer's `paid_share` = cost, everyone else's is 0. Each `owed_share` = their `total_cents` (tax, service and rounding included). Our split already sums exactly, so Splitwise's "shares must add up" check always passes.
- `description` = bill title. `date` = bill date. `currency_code` = **bill currency** (the receipt's truth). If a manual rate is set, it goes in the notes.
- `details` = an itemised line per person (e.g. *Maya: Mala tang 12.80, Rice 1.50, share of tax/service 2.10*) so Splitwise shows *why*. There's no "via even" promo line.
- Optional receipt photo (while we still hold it: 90 days). Best effort: if Splitwise refuses the file, the expense still goes through.

Success: *In Splitwise · Ski trip* on the bill page, Summary and Home list, with **Open Splitwise**.

### 5.3 Keeping it in step (no duplicates)

- `splitwise_expenses(bill_id → sw_expense_id, sw_group_id, sent_version, sent_by)`. Sending again **updates** (`update_expense`), never creates.
- When the bill's version moves past `sent_version`, show *Changed since you sent it · Update Splitwise*, with one tap.
- Deleting a bill that's in Splitwise asks *Also delete it in Splitwise?* (default yes, via `delete_expense`).
- **Who can send**: the bill owner (they hold the people, payer and currency). Members see the badge.
- **Balances (decision D1)**: recommended, once a bill is in Splitwise, **Splitwise owns its balance**. The bill drops out of even's Balance column and settle-up, and its Paid toggles are replaced by *Settle up in Splitwise*. Two ledgers for one dinner is the confusion to avoid.

### 5.4 Groups

- Splitwise groups are shared objects (everyone sees them), while even groups are personal (owner decision). We **link** them, we don't merge them: the even group editor gets *Splitwise group* (choose one, or *Create "Ski trip" on Splitwise* via `create_group` with the mapped members).
- Group expenses need everyone to be a **member of that group**. If someone mapped isn't one, the sheet says *Ben isn't in Ski trip on Splitwise · Add him* (`add_user_to_group`), with one tap and no leaving.
- Simplifying is Splitwise's own group setting (`simplify_by_default`). even doesn't simplify bills that are in Splitwise.
- **Import** (also streamlines adding people): People → Add someone → **From Splitwise** lists your Splitwise friends/group, and ticking them creates placeholders already mapped (and linked when they're an even account with that email). *New group from Splitwise* does the same for a whole group.

### 5.5 Mapping memory

`splitwise_people(owner_id, person_id → sw_user_id, sw_name)`, saved on every successful send. After the first bill with a crowd, later bills need **zero** matching taps.

### 5.6 Failure states (all in our voice, no raw Splitwise text)

| Case | Message | Action |
|---|---|---|
| 401 | Splitwise signed you out of even | Reconnect (keeps the sheet's choices) |
| 429 / 5xx | Splitwise is busy. Nothing was sent | Try again (idempotent: we check `sent_version` first) |
| `errors` non-empty | Splitwise didn't take it: {mapped reason} | e.g. "Ben isn't in this group" → Add him |
| Currency unsupported | Splitwise doesn't support {code} | Send in {settle currency} instead (when a rate exists) |

## 6. Backend & schema

- **Migration 0009**: `splitwise_connections(profile_id PK, sw_user_id, sw_name, sw_email, token_enc, connected_at, last_error_at)`, `splitwise_people`, `splitwise_expenses`, `splitwise_oauth_states(nonce PK, profile_id, next, expires_at)`, `groups.sw_group_id`, `friendships.person_id`, `profiles.friend_link_nonce`.
- **Layering** (per playbook): `integrations/splitwise.py` (httpx client plus a `FakeSplitwise` like `FakeSupabaseAdmin`), `core/splitwise_payload.py` (pure: SplitOut → by-shares form fields, unit-tested with `shared/split-vectors.json` so cents always add up), `services/splitwise.py`, `api/splitwise.py`.
- **Routes**: `GET /me/splitwise`, `POST /me/splitwise/authorize` → `{url}`, `POST /me/splitwise/connect`, `DELETE /me/splitwise`, `GET /me/splitwise/directory` (friends + groups, cached 5 min per user), `POST /bills/{id}/splitwise` (send or update), `DELETE /bills/{id}/splitwise`.
- **Env (Render)**: `SPLITWISE_CLIENT_ID`, `SPLITWISE_CLIENT_SECRET`, `SPLITWISE_TOKEN_KEY`, `SPLITWISE_REDIRECT_URI`. Added to `scripts/provision/render.py`. The feature hides itself when they're unset.
- **Owner actions**: register two apps at secure.splitwise.com/apps (prod callback `https://even-split.pages.dev/connect/splitwise`, dev `http://localhost:5173/connect/splitwise`), and email developers@splitwise.com.
- **Cost**: $0. There are no new services, and the calls are small and on user action only.

## 7. Phasing

1. **People streamline** (no Splitwise): one Add box, request carries placeholder, friend link/QR, Account Profile, small fixes. Tests: accept links the placeholder (no duplicate), friend-link consent and blocks, the picker's email path. Playwright: the 3-tap path.
2. **Splitwise connect** + `/privacy` page.
3. **Add to Splitwise** (between friends, then groups), mapping memory, update/delete sync, the D1 balance rule.
4. **Import from Splitwise** and group linking.

Each phase follows the usual pattern: a feature branch, a handover file, and the owner merges.

## 8. Decisions for the owner

**Answered 2026-12-20:** D1 Splitwise always owns a bill once it's transferred, and otherwise even keeps it. D2 bundle. D3 instant friend link. D4 proceed, since it isn't commercialised, but always have a good fallback in even.

- **D1** Once a bill is in Splitwise, does Splitwise own its balance (recommended), or do both apps track it?
- **D2** Should a friend request carry the matching placeholder, so one accept links it (recommended)? Or keep the two-step link?
- **D3** Friend link/QR with instant friendship: yes (recommended) or no?
- **D4** Terms risk: build now and email Splitwise in parallel (recommended), wait for their reply first, or build it for your account only behind a flag?
- Defaults unless told otherwise: send in the bill currency; only the owner sends; attach the receipt photo when we have it; no "via even" text in Splitwise notes.
