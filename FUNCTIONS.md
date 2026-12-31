# TFVN Bot — Function Catalog

This document lists every user-facing command and background feature the bot currently implements. Command availability depends on which cogs are loaded (`ENVIRONMENT=production` loads all public modules under `cogs/`; development uses `dev_cogs.txt`) and on `DISABLED_COGS`.

**Default prefix:** `!tf ` (space after the token; configurable via `COMMAND_PREFIX`).

Examples below use that default. Replace with your configured prefix if different.

**Access notes:**

| Label | Meaning |
| --- | --- |
| Everyone | Any member who can use bot commands in the channel |
| Booster | Server booster (has premium subscription status) |
| Moderator | Requires the listed Discord permission(s) |
| Administrator | Requires Administrator (and any listed extra permission) |
| Bot owner | Discord application owner recognized by the bot |
| NSFW channel | Must be used in a Discord NSFW-marked channel |
| Beta | Requires a role listed in Mongo `BETA_ROLE_IDS` |
| Channel-bound | Only works in a configured game/feature channel |

---

## Help & discovery

| Command | Access | Description |
| --- | --- | --- |
| `help [topic]` | Everyone | Replies to the invoking message with the full bot catalog, covering commands and automatic features even in partial development profiles. Individual command availability still depends on loaded cogs/configuration; only the NSFW topic is channel-gated |
| `mod` | Everyone | Opens the same menu focused on moderation; each listed command enforces its own Discord permission |
| `nsfw` | NSFW channel | Opens the same help menu focused on the NSFW topic; outside NSFW channels the bot warns and deletes the prompt |

---

## General

| Command | Access | Description |
| --- | --- | --- |
| `hello` | Everyone | Greets the invoking user |
| `invite` | Everyone | Replies with the bot invite link (`INVITE_LINK` env) |
| `verify` | Everyone | Points the user to the verification channel (`VERIFY_CHANNEL` env) |
| `role_exam @user` | Manage Roles | Invite the target to a private 20-question exam loaded from `data/role_exam.json`. Meeting the configured percentage grants its configured non-privileged role; failure or timeout requires staff to start a new attempt |
| `self_unverified` | Everyone (guild) | Confirm Yes/No to drop your own verified/NSFW-access role. Cancel or timeout requires running the command again. After confirmation, staff must grant the role again |
| `ping` | Everyone | Heartbeat / liveness reply |
| `beta_preview` | Beta | Confirms the member has a configured Beta role |
| `server_stats` | Administrator | In-memory uptime, command, and error counts since process start; 10s per-guild cooldown |
| `operation_dashboard` | Administrator | Opens the bot/server health dashboard with refresh, private Doctor diagnostics, guild command audit, CSV export, guarded log-pruning controls, and Nhật ký xác minh; the joined-server manager and lifecycle history are private Bot owner controls |
| `bot_status` | Administrator (guild) | Opens the activity setup panel with a type dropdown, text/duration form, random reset, refresh, and close controls |
| `bot_status set <type> <duration> <text>` | Administrator (guild) | Replaces the bot-wide activity temporarily, pausing random rotation |
| `bot_status show` | Administrator (guild) | Shows the current activity and override expiration |
| `bot_status reset` | Administrator (guild) | Ends the temporary override and immediately resumes random activity rotation |
| `leave` | Administrator | Makes the bot leave the current guild |
| `setup` / `diagnose` | Manage Guild (subcommands) | Setup diagnostics group |
| `setup check` | Manage Guild | Uses shared Doctor diagnostics to check environment/configuration, database, permissions, IDs, and enabled-feature health |

**Module:** `cogs.general`, `cogs.onboarding.role_exam`, `cogs.operation.*`

`bot_status` shows the current activity, rotation mode, and override expiration.
Select an activity type to open a form for its text and duration (default `1h`).
**Đổi ngẫu nhiên** immediately ends the override and selects a random activity;
**Làm mới** refreshes the display; **Đóng** disables the panel. Only its opening
Administrator can use a panel, with current guild and Administrator permission
checked on every action and form submission. Controls expire after three minutes;
open a fresh panel by running `bot_status` again. Panel close or timeout does not
cancel the bot's temporary status.

The prefix shortcut `bot_status set PLAYING 2h Fortnite` displays a temporary
activity for two hours; `bot_status show` sends a text summary and usage.
Supported types are `PLAYING`, `WATCHING`, `LISTENING`, `STREAMING`, `COMPETING`,
and `CUSTOM`; streaming retains the existing fixed stream URL. Duration is a
positive integer followed by `m`, `h`, or `d`, from `1m` through `24h` (`1d`).
Text must be a single nonempty line of 1–128 characters. Any joined server's
Administrator can replace or reset the same global override; panel submissions,
random-reset buttons, `set`, and `reset` share a 10-second bot-wide cooldown.
Expiration or reset immediately selects a
random activity and resumes the usual random 5–15 minute rotation. Overrides
are held only in memory and also end on bot restart or status-cog reload.

`operation_dashboard` shows readiness, environment, uptime, Discord latency, guild/member/channel totals, MongoDB health, retained log count, and recent command outcomes. Audit browsing and CSV/prune responses are private to the administrator. Audit and export ranges are 7, 30, or 90 days, or all retained records; exports above 100,000 rows must use a narrower range. Pruning can remove records older than 30, 90, or 180 days, or clear the guild's retained history after an additional confirmation. Recognized guild prefix commands and dashboard export/prune actions are stored in the guild-scoped `operation_logs` collection; direct messages and unknown commands are not logged.

**Nhật ký xác minh** is a separate private panel on the same dashboard. It lists newest-first approvals from `verification_logs`, five per page, for 7, 30, or 90 days, or all retained rows. The default range is all retained approvals. The browser shows at most the newest 1,000 rows in the selected range and still displays that range's full count. Each row shows when the grant happened, the moderator, the member, and the role. The panel lasts 180 seconds and rechecks the opening administrator. It is not included in audit browsing, CSV export, or pruning. Approvals recorded before this journal existed cannot be reconstructed.

The **🩺 Doctor** button opens a private, read-only Vietnamese report for the
clicking administrator, with error/warning totals, scan time, suggested fixes,
and five findings per page. Previous, Next, and Refresh controls remain available
for 180 seconds and recheck the opening user, server, and current Administrator
permission. Healthy scans say explicitly that no problems were found. Doctor
checks enabled features in the current server, including selected extensions
that failed to load, while skipping disabled features and known other-server
targets. It checks required environment and legacy shared feature settings, channel
permission overrides, guild permissions, hierarchy for roles the bot manages,
runtime intents, cached settings needing reload, and MongoDB availability. Reports contain no secret
values or raw exceptions, suppress mentions, and are not saved. The same collector
backs `setup check`; Doctor does not require that command's cog to be loaded.
These legacy configuration checks do not inspect announcement overrides in
`bot.guild_vars`.

When the Administrator is also the Bot owner, the dashboard adds two private controls. The joined-server manager lists every guild currently connected to the bot and can leave a selected guild only after confirmation; it cannot leave the guild where `operation_dashboard` was invoked. The standalone `!tf leave` command remains unchanged and still leaves its current guild immediately. The lifecycle panel shows the 10 newest `initial_ready`, `reidentified`, or `resumed` events for the current environment. These append-only global events are retained indefinitely in `bot_lifecycle_events`; they are separate from `operation_logs` and are never included in guild audit browsing, CSV exports, or pruning.

On SIGINT or SIGTERM, the process enters graceful drain mode. Commands admitted before the signal finish normally; later prefix commands receive a shutdown notice and do not execute. Discord closes after the active command set is empty. A second signal forces immediate closure.

---

## Triggered replies

Guild administrators can configure persistent, case-insensitive automatic replies. `contains` matches a phrase anywhere in a message; `exact` requires the entire normalized message to match. Replies cannot generate mentions.

Rules are stored in plaintext and shown to administrators by `triggerreply list`; an `exact` phrase can behave like a secret code but should not be used as an authentication secret.

| Command | Access | Description |
| --- | --- | --- |
| `triggerreply add contains <phrase> \| <reply>` | Administrator | Reply when a message includes the phrase |
| `triggerreply add exact <phrase> \| <reply>` | Administrator | Reply only when the whole message matches |
| `triggerreply update <ID> <contains\|exact> <phrase> \| <reply>` | Administrator | Replace a rule while preserving its ID |
| `triggerreply list` | Administrator | List configured rules and their numeric IDs |
| `triggerreply remove <ID>` | Administrator | Delete a configured rule |

Examples:

```text
!tf triggerreply add contains dit me vnpt | vnpt nhu con cac
!tf triggerreply add exact [A SECRET CODE] | something
!tf triggerreply update 2 exact [NEW SECRET CODE] | new response
```

**Module:** `cogs.interaction.triggered_reply`

---

## AFK reminders

| Command | Access | Description |
| --- | --- | --- |
| `afk` | Everyone | Shows AFK subcommand guide |
| `afk dynamic [reason]` | Everyone | AFK until the user posts a message again |
| `afk time` | Everyone | Interactive timed AFK setup |
| `afk clear` | Everyone | Clear active AFK early |
| `afk check` | Everyone | List unread pings received while AFK |

**Background (`afk_monitor`):** detects mentions of AFK members, stores pings, and clears dynamic AFK when the user returns.

**Module:** `cogs.afk_remind.*`

---

## Announcements (automatic)

No user commands. Event listeners only:

| Event | Behavior |
| --- | --- |
| Member join | Welcome embed in `JOIN_CHANNEL` (rules / role channel pointers) |
| Member leaves voluntarily | Leave announcement in `BYE_CHANNEL` |
| Member kick | Kick announcement in `BYE_CHANNEL` (requires View Audit Log for reliable detection) |
| Member ban | Ban announcement in `BYE_CHANNEL` |

**Module:** `cogs.announcement.*`

---

## Content of the day

| Command | Access | Description |
| --- | --- | --- |
| `random_femboy` | Everyone | Shows a random saved femboy image with optional social metadata |
| `random_femboy list` | Manage Messages (guild) | Browses numbered images in `_id` order with **Trước** and **Sau**. **Xóa** opens a confirmation for the displayed image |
| `random_femboy delete <number>` | Manage Messages (guild) | Previews the image at that number in the current list. **Xác nhận xóa** deletes its MongoDB document |

**Module:** `cogs.cotd.random_femboy`

The commands read from `images` with `image_collection: femboy` and display the
photo inside the embed. Discord refreshes attachment URLs from their base URL.
The list starts at 1, and numbers can change when the collection changes. Check
the preview before confirming. Deleting from the list displays the image now at
that position, or the last available image. The list and confirmation buttons
are available to the member who ran the command for three minutes.

---

## Economy — Trap Coins

| Command | Aliases | Access | Description |
| --- | --- | --- | --- |
| `daily` | — | Everyone | Once per UTC day; grants **10** Trap Coins |
| `user_balance` | `balance` | Everyone | Show current Trap Coin balance |
| `user_transactions` | `transactions` | Everyone | Last 10 transaction log entries |
| `add_tc @member <amount> [reason]` | `give_tc`, `grant_tc` | Administrator | Credit a non-bot member 1–1,000,000,000 Trap Coins; logs `admin_add_tc` |
| `remove_tc @member <amount> [reason]` | `sub_tc`, `subtract_tc`, `take_tc` | Administrator | Debit a non-bot member 1–1,000,000,000 Trap Coins if the balance is sufficient; logs `admin_remove_tc` |
| `set_tc @member <amount> [reason]` | `set_balance` | Administrator | Set a non-bot member’s balance to 0–1,000,000,000; logs delta as `admin_set_tc` |
| `check_tc [@member]` | `tc_balance` | Administrator | Inspect a non-bot member’s Trap Coin balance (default: author) |

### Shop

| Command | Aliases | Access | Description |
| --- | --- | --- | --- |
| `shop` | `store` | Everyone | Open an owner-locked interactive catalog to buy, use, and inspect inventory |
| `shop buy <item_id>` | — | Everyone | Purchase a catalog item or renew custom role/room for 30 days; 2 calls per 5 seconds per user |
| `shop inventory [@member]` | `inv` | Everyone | View owned shop items |
| `shop use <item_id>` | — | Everyone | Equip a badge, apply a purchased role, or create/edit a custom role/room with active paid time |
| `shop unequip` | — | Everyone | Clear active badge |
| `shop add_role <id> <price> @role [description]` | — | Manage Guild | Add/update a sellable role priced 1–1,000,000,000 TC |
| `shop add_badge <id> <price> <display name>` | — | Manage Guild | Add/update a badge item priced 1–1,000,000,000 TC |
| `shop add_custom_role <price> [description]` | — | Manage Guild | Add/update the guild `custom_role` listing priced 1–1,000,000,000 TC |
| `shop add_custom_room <price> [description]` | — | Manage Guild | Add/update the guild `custom_room` listing priced 1–1,000,000,000 TC per 30 days |
| `shop remove <item_id>` | `disable` | Manage Guild | Hide an item from the shop |

Shop item IDs are 1–32 lowercase letters, digits, `_`, or `-`, and must start with a letter or digit. The IDs `custom_role` and `custom_room` are reserved for paid personal resources.

Each custom-role/room purchase adds 30 days from payment or the remaining expiry,
whichever is later. `shop use custom_role` opens the color/name designer;
`shop use custom_room` opens the private-room name/member-limit editor. Rooms share
the configured booster category. A new shop custom role uses
`BOOSTER_CUSTOM_ROLE_ANCHOR_ID` when it is set, and is placed directly under
that role. Members may have one personal role and one room
across booster/shop, including active paid time before creation. Leaving deletes
the resource but retains paid time, which continues elapsing. Expired resources are
deleted on startup and every minute; failed deletions retry. Existing permanent
shop custom-role purchases receive one 30-day migration grace period. Ordinary
catalog roles, badges, and booster perks retain their current rules.

Both creation paths recheck saved roles before creating one and serialize requests
for the same member. If a saved role is missing from the bot's cache, Discord must
confirm its absence before it can be recreated; a failed lookup asks the member
to retry. Finished or expired shop panels and role editors release their UI state.

**Module:** `cogs.daily_reward.*`, `cogs.economy.shop`, `cogs.economy.shop_custom_role`, `cogs.economy.shop_custom_room`

---

## Tiên Lộ — Tu Tiên AFK

Tiên Lộ is a global, persistent cultivation game. Rewards are calculated from
timestamps when they are collected, so Bế Quan continues through bot restarts
without a background reward task. A player may run either Bế Quan or Bí Cảnh,
never both at the same time.

| Command | Aliases | Access | Description |
| --- | --- | --- | --- |
| `tutien` | `cultivate` | Everyone | Open the owner-only Tiên Lộ dashboard with panels for Cảnh giới, Phái & Thiên phú, Chợ, Kho & Trang bị, and Tháp Thí Luyện & Bí Cảnh |
| `tutien batdau` | — | Everyone | Create a cultivation profile and begin Bế Quan |
| `tutien thucong` | — | Everyone | Collect at least 10 minutes of AFK rewards, then automatically resume the selected focus |
| `tutien huong <canbang\|tinhtu\|khaikhoang>` | — | Everyone | Select balanced, Tu Vi-focused, or Linh Thạch-focused cultivation |
| `tutien dotpha` | — | Everyone | Attempt the next breakthrough when resource and tower requirements are met |
| `tutien phai [kiem\|the\|dan]` | — | Everyone | Open the Phái & Thiên phú panel, or choose Kiếm Tu, Thể Tu, or Đan Tu at Luyện Khí 1 |
| `tutien phai reset` | — | Everyone | Clear the class and refund all talent points for a realm-scaled fee; seven-day cooldown |
| `tutien thienphu` | — | Everyone | Open the Phái & Thiên phú panel with talent IDs, effects, ranks, and unallocated points |
| `tutien thienphu tang <talent_id> [points]` | — | Everyone | Allocate one or more points to a talent belonging to the selected class |
| `tutien dongphu` | — | Everyone | View cave level, bonuses, capacity, and the next upgrade price |
| `tutien dongphu nangcap` | — | Everyone | Buy the next cave level when enough Linh Thạch is available |
| `tutien choden` | — | Everyone | Open the Chợ panel with permanent stock and four deterministic ICT-date offers |
| `tutien mua <item_id>` | — | Everyone | Buy one market item with Linh Thạch |
| `tutien kho` | — | Everyone | Open the Kho & Trang bị panel |
| `tutien trangbi <item_id>` | — | Everyone | Equip an owned item in its fixed slot |
| `tutien phanra <item_id>` | — | Everyone | Salvage one equipment item into crafting fragments |
| `tutien luyen [recipe_id]` | — | Everyone | View fixed recipes or craft one guaranteed item |
| `tutien thiluyen [tang]` | — | Everyone | Challenge the next uncleared floor of the 30-floor tower |
| `tutien bicanh` | — | Everyone | Open the Tháp Thí Luyện & Bí Cảnh panel |
| `tutien bicanh start <linhduoc\|cokhoang\|yeuthuson> <2\|4\|8>` | — | Everyone | Begin a timed expedition in the selected zone |
| `tutien bicanh claim` | — | Everyone | Collect a finished expedition |
| `tutien bicanh cancel` | — | Everyone | Cancel an active expedition without rewards and resume Bế Quan |
| `tutien doido` | — | Everyone | Show exchange rates and remaining weekly limits |
| `tutien doido mua <amount_tc>` | — | Everyone | Spend up to 50 TC/week at 1 TC = 10 Linh Thạch |
| `tutien doido ban <so_linh_thach>` | — | Everyone | Sell Linh Thạch at 20 per TC, receiving at most 20 TC/week |
| `tutien profile [@member]` | — | Everyone | View your profile or another member's public global profile |
| `tutien top` | — | Everyone | Rank public profiles among visible members of the current guild |
| `tutien riengtu [public\|private]` | — | Everyone | View or explicitly set profile visibility |

### Progression rules

- Available realms are Phàm Nhân, Luyện Khí 1–9, four Trúc Cơ stages, and four
  Kim Đan stages. Excess Tu Vi remains after a successful breakthrough.
- Base AFK storage is 24 hours. Each purchased Động Phủ level adds four hours and
  5% production; level seven reaches the cave's maximum upgrade bonus.
- Cân Bằng earns 100% Tu Vi / 100% Linh Thạch, Tĩnh Tu earns 125% / 60%, and
  Khai Khoáng earns 75% / 150%.
- Minor breakthroughs are guaranteed. Major breakthroughs begin at 70%, gain
  ten percentage points of pity after each failure, and succeed on the fourth
  attempt at the latest. Failure preserves Tu Vi, equipment, and realm progress,
  charges a base 25% of the Linh Thạch cost (reducible to 10% through Thể Tu's
  Hộ Mạch talent), and starts a one-hour retry cooldown.
- Each class has three five-rank talents. Talent/class resets refund allocated
  points, cost `1,000 × current realm index` Linh Thạch, and have a seven-day
  cooldown.
- Equipment has four fixed slots and visible deterministic stats. The shop has no
  paid reroll; crafting is guaranteed; boss equipment is guaranteed on the tenth
  eligible clear through a visible pity counter.
- Weekly exchange limits reset Monday at 00:00 `Asia/Ho_Chi_Minh`. The unequal
  buy/sell rates prevent exchange arbitrage.

The dashboard edits its existing message and has five owner-only panels:
Cảnh giới (Bế Quan, đột phá, Động Phủ), Phái & Thiên phú, Chợ, Kho & Trang bị,
and Tháp Thí Luyện & Bí Cảnh. Prefix subcommands remain complete fallbacks.
`tutien phai`, `tutien thienphu`, `tutien choden`, `tutien kho`, and
`tutien bicanh` open the matching panel. Destructive actions (tẩy tủy, phân rã,
hủy Bí Cảnh) require a second confirmation click. The dashboard and its
components are restricted to the invoking member. Replies mention only that
member; an unauthorized component click receives an ephemeral denial. Profiles
are global, but private profiles are absent from guild leaderboards.

**Persistence:** versioned `user_accounts.cultivation` state, append-only
`cultivation_events`, and TC exchange records in `transaction_logs`. Trap Coin
remains in `user_accounts.balance` so an exchange updates both currencies in one
account write.

**Module:** `cogs.cultivation.cultivation`,
`cogs.cultivation._cultivation_helpers`

---

## Minigames

| Command | Access | Description |
| --- | --- | --- |
| `blackjack [n]` | Everyone | Solo Blackjack against the dealer on a rendered table; wagers `n` TC (default 5, range 5–1,000,000), wins pay 1:1, natural profit pays 3:2 rounded down to whole TC, and pushes/timeouts return the stake. After a hand the same panel offers **Chơi lại** and **Đổi cược** (5–1,000,000 TC) without opening a new table |
| `poker [n]` | Everyone | Solo five-card draw against the dealer on a rendered table; wagers `n` TC (default 5, range 5–1,000,000), allows one draw of up to three cards, wins pay 1:1, and ties/timeouts return the stake. After a hand the same panel offers **Chơi lại** and **Đổi cược** (5–1,000,000 TC) without opening a new table |
| `slot` | Everyone | Slot machine with a rendered cabinet and replay button; costs **5** Trap Coins; three matching symbols credit **100** TC and a pair credits **10** TC |
| `flip_coin <head\|tail> <n>` | Everyone | Coin flip bet of `n` Trap Coins (needs ≥5 TC to play); win pays 2× stake |
| `sicbo [n]` | Everyone | Solo Sic Bo (Tài/Xỉu/Bộ ba) on a rendered board; wagers `n` TC (default 5, range 5–1,000,000); Tài/Xỉu pay 1:1, Bộ ba pays 30:1 including the stake, triples lose Tài/Xỉu, and timeouts return the stake. After a round the same panel offers **Chơi lại** and **Đổi cược** (5–1,000,000 TC) without opening a new table |
| `crocodile` | Everyone (guild only) | Show the caller's newest 10 pending or active Crocodile Dentist games in the current server |
| `crocodile challenge [teeth] @user1 [@user2 @user3 @user4]` | Everyone (guild only) | Create a 2–5 player challenge; `teeth` must precede the mentions, defaults to 13, and accepts 2–25 |
| `crocodile fire <game_id>` | Host (guild only) | Recreate the authoritative invitation or gameplay panel for an open game in the current channel without resetting its state or deadlines |
| `noitu` | Channel-bound | Word-chain rules embed. A valid move leaving no unused continuation wins **50 TC**. Recognized tone-placement variants such as `nguỵ` and `ngụy` count as the same move. |
| `noitu status` | Channel-bound | Current word and used-word list |
| `noitu top` | Channel-bound | All-time win leaderboard from `transaction_logs` (`word_connect_win`); top 10 by win count |
| `noitu hint` | Channel-bound | Hint for the chain |
| `noitu end` | Channel-bound | Reset the current game without awarding TC |
| `noitu analyze` | Channel-bound | Rate the latest player move in the current round by checking legal replies, counters, and the choices available when the move was played. |
| `vtv` | Channel-bound | Vua Tiếng Việt rules + current scramble; the first correct solver wins **10 TC** |
| `vtv status` | Channel-bound | Current puzzle status |
| `vtv top` | Channel-bound | All-time win leaderboard from `transaction_logs` (`vietnamese_king_win`); top 10 by win count |
| `vtv next` | Channel-bound | Skip the current puzzle and start a new letter-scramble round without awarding TC |
| `vtv hint` | Channel-bound | Reveal a letter hint; exhausting hints starts a new round without awarding TC |

`noitu analyze` applies the first matching rating below. It excludes phrases already
used before the move and any phrases played along the hypothetical line. A winning
move leaves the next player with no legal reply.

| Rating | When it applies |
| --- | --- |
| Forced | The player had only one legal choice. |
| Blunder | The next player has an immediate winning reply. |
| Miss | A different choice would have won immediately. |
| Brilliant | Every legal reply allows an immediate winning counter. |
| Great | Every other choice would have given the next player an immediate win. |
| Good | The move avoids an immediate loss and at least one other choice was also safe. |

**Background:** Crocodile Dentist stores pending and active games in
`crocodile_games`, so invitation responses, turns, pressed teeth, and the hidden
dangerous tooth survive restarts. Invitees have five minutes to respond; declined
or unanswered invitees are removed, and the game starts only if at least one
invitee accepts. One hidden dangerous tooth ends the game immediately; otherwise
turns cycle in host-first order. Active games cancel after seven days without a
valid tooth press. `noitu` and `vtv` also accept plain messages in their configured
channels for gameplay. Vua Tiếng Việt awards **10 TC** to the first correct solver;
Nối Từ awards **50 TC** for a valid move that leaves no unused continuation.
Hint-assisted wins remain eligible. Ordinary connecting moves, manual resets,
skipped puzzles, and hint exhaustion award nothing. Rewards have no entry fee or
daily cap, use the existing global account balance, and create an account when
needed. Winner announcements show the credited reward; transaction history labels
these credits “Thắng Vua Tiếng Việt” and “Thắng Nối Từ”. Reward amounts are fixed
and require no new configuration. `vtv top` and `noitu top` rank those same win
credits all-time and bot-wide. Order is win count, then total TC, then the
earlier most-recent win, then user ID. They reuse `transaction_logs`, do not ping
mentions, and stay silent outside a configured game channel.

**Module:** `cogs.minigames.*`; the interactive casino cogs are
`cogs.minigames.blackjack.blackjack`, `cogs.minigames.poker.poker`,
`cogs.minigames.slot_machine.slot_machine`, and `cogs.minigames.sicbo.sicbo`;
persistent Crocodile Dentist lives in `cogs.minigames.crocodile_dentist.crocodile`.
`sicbo_start` remains an alias of `sicbo`.

---

## Wrapped 2026

| Command | Access | Description |
| --- | --- | --- |
| `wrapped_2026` | Everyone (guild) | Posts the requesting member's 2026 chat recap in the current channel |

Use the configured prefix, for example `!tfd wrapped_2026`. The first card
appears in the channel immediately. The requester can use **Trước** and **Sau**
to browse the fourteen portrait PNG cards.
They include message totals, first and most recent active dates, longest streak,
monthly and weekday charts, busiest hour, busiest date, up to three eligible
channels, up to three longest sent messages by character count, and the total
images uploaded. **Tin nhắn dài nhất** shows counts and dates in Vietnam time.
A link to the original appears when its public, non-NSFW text channel is visible
to the member and they can read its message history. **Ảnh đã gửi** counts each
image attachment, including GIF uploads. It excludes links, embeds, and stickers,
and shows that data is unavailable when the snapshot lacks an image count.
**Bạn hay trả lời** shows the reply count and its share of sent messages.
**Kênh quen thuộc** renders Unicode emoji in color and preserves box-drawing
dividers such as `┆`. Unsupported separators such as `︱` use readable equivalents.
**Emoji dùng nhiều nhất** ranks up to three emoji by how often you sent them.
Its card shows custom emoji artwork from Discord, using a still image for
animated emoji and a shortcode when the artwork is unavailable.
**Bạn hay trò chuyện với ai** shows current members you replied to most often.
**Bạn đã viết bao nhiêu?** shows the available character, word, and link totals.
It estimates how many book pages you wrote at 2,000 characters per page when
the character total is available. It displays known zeroes and reports missing
data if the snapshot contains none of these totals.
The recap shows the page as text if image rendering fails or the bot lacks
**Embed Links** or **Attach Files** in the channel.

Everyone who can see the channel sees the current page. Only the requester
can change the page. Controls expire after three minutes of inactivity, and
the last card stays visible. Run the command again to post the latest recap.

December previews are updated at 07:00 Vietnam time using data through the
previous day. The final includes December 31 and stays available after
publication. The report shows its cutoff even if the next refresh is delayed.

**Module:** `cogs.wrapped_up.wrapped_2026`

---

## Fun meters & cards

Most meters accept an optional `@member` (default: author). Scores are deterministic/daily-style fun output with staged loading where implemented.

| Command | Aliases | Description |
| --- | --- | --- |
| `gay` | — | Gay meter |
| `les` | `les_meter`, `lesbian` | Lesbian meter |
| `ship @user1 @user2` | — | Compatibility meter (two members required) |
| `penisize` | `peni`, `peni_size`, `ppsize` | Size meter |
| `titansize` | — | Fictional centimeter-size and cup meter |
| `aura` | — | Signed aura score (−/+) |
| `redflag` | `flags` | Red/green flag score (−10 green → +10 red) |
| `based` | — | Based meter |
| `brainrot` | — | Brainrot meter |
| `clown` | — | Clown meter |
| `cope` | — | Cope / seethe / mald meter |
| `cringe` | — | Cringe meter |
| `delulu` | — | Delulu meter |
| `gyatt` | — | Gyatt meter |
| `ick` | — | Ick meter |
| `mainchar` | — | Main-character energy |
| `npc` | — | NPC meter |
| `ohio` | — | Ohio meter |
| `rizz` | — | Rizz meter |
| `simp` | — | Simp meter |
| `skillissue` | — | Skill-issue meter |
| `touchgrass` | — | Touch-grass meter |
| `yapper` | — | Yap meter |
| `femboycard` | — | Personal femboy card from configured role names (`data/femboy_role.txt`), including current guild marriage (partner, rank, level, wedding date / days together, or single); issued with a signed TFVN proof that binds the member, role, guild, issuer, time, and saved snapshot; 10s per-user cooldown |
| `tarot [trải] [câu hỏi]` | `boi` | Interactive tarot: 1-card, 3-card past/present/future, 5-card cross, 7-card horseshoe, or 10-card Celtic Cross; cards start face down and the querent can flip each card or flip all; **Hướng dẫn** explains upright/reversed and each seat; card names are English; 20s per-user cooldown |
| `birthday` | — | Open the interactive month and day picker |
| `birthday set <day> <month>` | — | Register a birthday directly (announced by scheduled task) |

**Module:** `cogs.funny_things.meters.*`, `cogs.funny_things.cards.femboy_card`, `cogs.funny_things.tarot.tarot`, `cogs.funny_things.birthday.birthday`

---

## Social interactions

| Command | Aliases | Access | Description |
| --- | --- | --- | --- |
| `kiss @user` | — | Everyone | Kiss interaction + GIF; increments stats |
| `hug @user` | — | Everyone | Hug |
| `pat @user` | — | Everyone | Headpat |
| `slap @user` | — | Everyone | Slap |
| `punch @user` | — | Everyone | Punch |
| `hit @user` | — | Everyone | Hit |
| `poke @user` | — | Everyone | Poke |
| `cuddle @user` | — | Everyone | Cuddle |
| `snuggle @user` | — | Everyone | Snuggle |
| `boop @user` | — | Everyone | Boop nose |
| `handhold @user` | `holdhand` | Everyone | Hold hands |
| `bonk @user` | — | Everyone | Bonk |
| `bite @user` | `nom` | Everyone | Bite |
| `stare @user` | — | Everyone | Stare |
| `lick @user` | — | Everyone | Lick |
| `smack @user` | — | Everyone | Affectionate punch (đấm yêu) |
| `sniff @user` | — | Everyone | Sniff |
| `kidnap @user` | — | Everyone | Playful kidnap / carry |
| `tickle @user` | — | Everyone | Tickle (self allowed) |
| `pinch @user` | — | Everyone | Cheek pinch |
| `wave @user` | — | Everyone | Wave |
| `blush @user` | — | Everyone | Make the target blush (self allowed) |
| `highfive @user` | `brofist` | Everyone | High five |
| `feed @user` | — | Everyone | Feed |
| `wink @user` | — | Everyone | Wink |
| `avatar [@user]` | `av`, `global_avatar`, `globalav` | Everyone | Show Discord global avatar (default: author) |
| `server_avatar [@user]` | `sav`, `guild_avatar`, `serverav` | Everyone (guild) | Show server avatar, or global avatar if unset |
| `propose @user` | — | Everyone (guild) | Propose marriage; partner presses Yes/No (5m); expired proposals update UI) |
| `marriage [@user]` | `marry`, `marriage_status` | Everyone (guild) | Marriage status embed (rank, level, XP, anniversary) |
| `marriage help` | — | Everyone (guild) | Rules: XP, ranks, cooldowns |
| `marriage top` | `lb`, `leaderboard`, `rank` | Everyone (guild) | Top 10 couples by XP |
| `divorce` | — | Everyone (guild) | End active marriage after confirm buttons |
| `streak [@user]` | — | Everyone (guild) | `streak` lists every pair you have credited with, including broken chains. `streak @user` shows that one pair and a 16-week board with weekdays down the side (UTC+7; both reply to each other that day, or both join the same voice/stage channel) |
| `streak top` | — | Everyone (guild) | Top 10 live pair streaks in the server |
| `rank [r] [action]` | `ranking` | Everyone | All-time bot-wide interaction leaderboards (`r` = receivers); action can be kiss, hug, pat, slap, punch, hit, poke, cuddle, snuggle, boop, handhold, bonk, bite, stare, lick, smack, sniff, kidnap, tickle, pinch, wave, blush, highfive, feed, or wink |
| `cat` | — | Everyone | Random cat image (external API) |
| `dog` | — | Everyone | Random dog image (external API) |
| `36` | — | Everyone | Static meme GIF reply |

**Module:** `cogs.interaction.user_interaction`, `cat`, `dog`, `meme_interaction`, `interact_streak`, `marriage`

`streak` lists every credited pair for the caller, including chains that have broken. `streak @user` shows the chain with that member and a 16-week board: weekdays run down the rows, each column is a week with one space between columns, and a filled block is a credited Vietnam day. Older rows without `active_dates` draw the stored chain from `last_active_date` and `current_streak`. `streak top` stays the live leaderboard. Pair streaks are guild-scoped. A Vietnam calendar day (UTC+7) counts only when both people take part: they reply to each other that same day, or both join the same voice or stage channel. A mention or a one-way reply does not count, and a reply the next day does not finish yesterday. The first completion that day continues the chain. Missing a day resets the current count to 1 on the next credit; the longest count is kept. Hitting **3, 7, 30, 100, or 365** days pings both members in that channel (the text channel for replies, or the voice channel when it can receive messages). Each of those milestones is noticed once per pair: rebuilding the same count after a broken chain does not ping again. A higher milestone they have never reached still pings the first time. Bots, webhooks, DMs, self-targets, and the guild AFK channel do not count.

All 25 SFW interactions require a non-bot target and have a 3-second per-command, per-user cooldown. Self-target is allowed only for `pat`, `slap`, `punch`, `hit`, `poke`, `bonk`, `smack`, `tickle`, and `blush`.

---

## NSFW features

> Adult content. Restrict to age-gated communities and NSFW channels. Follow Discord ToS and third-party API terms.

### Search

| Command | Access | Description |
| --- | --- | --- |
| `r34 <tags>` | NSFW channel | Rule34 image/video search |
| `gbr <tags>` | NSFW channel | Gelbooru image/video search |

### Interactions (NSFW channel, 3-second per-command, per-user cooldown)

| Command | Aliases | Description |
| --- | --- | --- |
| `nsfwrule` | — | Interaction rules embed |
| `bj @user` | — | Blowjob interaction |
| `rj @user` | — | Rimjob interaction |
| `hj @user` | — | Handjob (self allowed) |
| `fj @user` | — | Footjob interaction |
| `aj @user` | `assjob` | Assjob interaction |
| `tj @user` | `thighjob` | Thighjob interaction |
| `spank @user` | — | Ass spanking (self allowed) |
| `frot @user` | — | Frotting |
| `fuck @user` | — | Sex interaction |
| `cream @user` | — | Creampie |
| `3some @user1 @user2` | `threesome` | Threesome with two others |
| `orgy @user1 … @userN` | — | Orgy with 2–10 other members |
| `gangbang @user1 … @userN` | `gb` | Gangbang with 1–10 other members |
| `ride @user` | — | Ride |
| `fingering @user` | `finger` | Fingering (self allowed) |
| `facesit @user` | `sitface` | Facesitting |
| `ranknsfw [r] [action]` | `nsfwrank` | Current-UTC-month bot-wide leaderboards; action can be bj, rj, hj, fj, aj, tj, spank, frot, fuck, cream, 3some, orgy, gangbang, ride, fingering, or facesit |
| `mrank <month> <year>` | — | Administrator monthly NSFW ranking |

### Super-user controls

| Command | Access | Description |
| --- | --- | --- |
| `locknsfw @user` | Configured Queen role | Lock a member's NSFW interaction commands for 24 hours; successful use has a 3-day cooldown |
| `unlocknsfw` | Configured Queen role | End an active interaction lock created by the same Queen |

### Verification helpers (moderation)

| Command | Access | Description |
| --- | --- | --- |
| `verified @user` | Manage Roles | Grant configured verified/NSFW-access role. A new grant records the approving moderator in `verification_logs`; an existing role, a failed grant, `unverified`, and `self_unverified` do not |
| `unverified @user` | Manage Roles | Remove verified role |
| `self_unverified` | Everyone (guild) | Member self-service: confirm Yes/No to remove their own verified role. There is no self-service restore; they must ask staff (`verified`) again |

**Module:** `cogs.nsfw.*`, `cogs.interaction.nsfw_*`, `cogs.mod.verified`

---

## Booster perks

| Command | Aliases | Access | Description |
| --- | --- | --- | --- |
| `custom_role <color> <name>` | `booster_role` | Booster | Create a booster custom role (`#RRGGBB` or gradient `#RRGGBB,#RRGGBB`; optional PNG icon). Run without arguments for preset/custom colors, preview, and confirmation UI; the existing argument form remains supported |
| `update_custom_role <color> <name>` | `customroleupdate`, `boosterroleupdate` | Booster | Update the existing booster role. Run without arguments for the same guided color editor; the existing argument form remains supported |
| `custom_room <name>` | `booster_room` | Booster | Create a private voice room under the configured category. Run without arguments for a guided name/user-limit preview; the existing name argument remains supported |

**Background (`janitor_unboosted`):** scheduled cleanup of custom roles/rooms after boost expires.

When `BOOSTER_CUSTOM_ROLE_ANCHOR_ID` is set, a new booster custom role is placed directly under that role. The same anchor is used for a shop custom role. Updating a role does not move it again. A gradient color is stored only when the server has Enhanced Role Styles (`ENHANCED_ROLE_COLORS`). Otherwise the booster and shop role is created or updated with the primary color, and the reply says so. If the saved role was deleted, the update clears that record and tells the member to create the role again.

**Module:** `cogs.booster.*`

---

## Job reminders

| Command | Access | Description |
| --- | --- | --- |
| `jobremind` | Everyone | Subcommand guide |
| `jobremind add` | Everyone | Interactive timed DM reminder (duration then job name) |

**Background:** minute loop sends due DMs and removes completed task records.

**Module:** `cogs.job_remind.job_remind`

---

## Bedtime reminders

Guild administrators maintain one recurring daily sleep schedule per member. All
times use fixed Vietnam time (UTC+7); `H:MM` and `HH:MM` are accepted and shown as
`HH:MM`. The configured wake time is the next occurrence after bedtime.

| Command | Access | Description |
| --- | --- | --- |
| `bedtime` | Administrator (guild) | Open an interactive panel to add, remove, and page through schedules |
| `bedtime add @member <bedtime_HH:MM> <wake_HH:MM> #channel` | Administrator (guild) | Add or update the member's schedule and announcement channel |
| `bedtime remove <@member\|user_id>` | Administrator (guild) | Remove the member's schedule immediately; a saved ID works after they leave |
| `bedtime list` | Administrator (guild) | List the guild's schedules in pages without mentioning their members |

The panel is owner-locked and re-checks Administrator on every click. Add uses a
member select, a text/announcement channel select, and a modal for `H:MM` /
`HH:MM` times; remove uses a select of saved schedules, including members who
already left. Text subcommands remain as a shortcut.

**Background:** at bedtime the bot mentions the member once in the configured
channel. From bedtime (inclusive) until wake time (exclusive), every non-bot
message that member sends anywhere in the guild—including commands and
attachment-only messages—receives a mentioning reply in the same channel, with
no cooldown. The minute scheduler catches up after a restart only while the
current sleep window remains active.

Schedules are guild-scoped and persisted in `bedtime_reminders`; the message
listener uses an in-memory cache and does not query MongoDB for each message.

**Module:** `cogs.bedtime_remind.bedtime_remind`,
`cogs.bedtime_remind._bedtime_helpers`,
`cogs.bedtime_remind._bedtime_ui`

---

## Community utilities

### Giveaways

| Command | Aliases | Access | Description |
| --- | --- | --- | --- |
| `giveaway` | `ga` | Administrator / Manage Guild / Manage Messages | Open Discord create form (prize, duration, 1–20 winners, blacklist/bonus roles) in the current channel |
| `giveaway <duration> [winners] <prize>` | `ga` | Administrator / Manage Guild / Manage Messages | CLI shortcut to start a giveaway (e.g. `1h30m`, `2d`); uses guild role settings; persistent join/leave buttons |
| `giveaway settings` | `setting` | Administrator / Manage Guild / Manage Messages | Discord panel to set blacklist roles and bonus-win roles (x2–x20) for new giveaways |
| `giveaway list` | `ls`, `active` | Everyone (guild) | List active giveaways |
| `giveaway entries [message_id]` | `entrants`, `joined`, `who` | Everyone (guild) | Who joined a giveaway |
| `giveaway end [message_id]` | — | Host or Administrator / Manage Guild / Manage Messages | End early and pick winners; accepts an ID or replied giveaway message |
| `giveaway reroll [message_id] [winner_count]` | `rr` | Host or Administrator / Manage Guild / Manage Messages | Reroll 1–20 winners; accepts an ID or replied ended giveaway message |

Duration range: 10 seconds–30 days; max 20 winners. Empty `giveaway` opens a Discord modal; the public giveaway posts in the same channel. Guild role settings snapshot onto each giveaway at create: blacklist roles cannot join, bonus roles get `n` times the tickets when winners are drawn.

**Module:** `cogs.utils.giveaway`, `cogs.utils._giveaway_helpers`, `cogs.utils._giveaway_ui`

### Votes

| Command | Access | Description |
| --- | --- | --- |
| `vote [yesno\|multiple\|multiplechoice] [question]` | Everyone | Interactive poll (asks for duration; multiple-choice collects options). Ends on schedule with results |

### Other utils

| Command | Aliases | Access | Description |
| --- | --- | --- | --- |
| `highlight` | — | Everyone (guild) | Show the current unique non-bot 💀 threshold, eligible message content and SFW channel requirements, destination channel, and minimum interval between highlight posts in the server |
| `quote [image] [message_link\|message_id]` | `q`, `quotes` | Everyone (guild) | Quote a replied/current-channel message as a text embed by default. Add `image` before the optional link/ID to generate a PNG card with bundled offline emoji/symbol fallback fonts. Both modes use the author's server avatar when available, link to the original message, include a signed TFVN proof bound to the source snapshot, and have a 5s per-user cooldown |
| `hash_verify <proof_code>` | — | Everyone (guild) | Resolve a short `tfp1_…` code to its hidden signed token, require the requested/record/signed IDs to match, and verify the saved Femboy Card or quote snapshot against the signed digest. Full legacy `tfv1.…` tokens also work. Results are limited to the signed guild; private quote text is shown only in the exact source channel/thread with history access. Limited to 3 checks per 10 seconds per user |
| `softotp` | — | Everyone (guild) | Reply with the Discord Soft OTP panel and the notice that only the opener can use it. Get OTP is available to the opener; Verify is shown only when that opener has Administrator or Manage Server. Controls expire after 3 minutes |
| `softotp get <challenge>` | — | Everyone (guild) | Issue a guild-and-member-bound `tfotp1.<key-id>.<unix>.<code>` OTP for the given challenge and send it by DM. Different challenges such as `123456` and `jd3s1s` produce different codes. The token carries the active key version and issue time; changing `CONTENT_VERIFICATION_ACTIVE_KEY_ID` invalidates outstanding OTPs. If DMs are closed, a private reveal button is offered as a reply instead. Limited to 3 uses per 10 seconds per user |
| `softotp verify <challenge> <otp> [@user]` | — | Administrator / Manage Guild | Reject OTPs whose key version is not the current active key. With `@user`, confirm the OTP belongs to that claimed member so another person's code is a mismatch. Without `@user`, look up `tfotp1.<key-id>.<unix>.<code>` in the issuance registry, re-check HMAC against the active key, and report who minted it. Guessed Discord IDs are not accepted and members are not scanned. Limited to 5 checks per 20 seconds per user |
| `big_speaker <size> <message>` | `loa`, `speaker` | Everyone (guild) | Re-speak a message in large Discord markdown. **`size` is 1–6**; TC cost by size: **1 / 2 / 5 / 10 / 20 / 50**. Sizes 5–6 add separators; 6 is bold H1. Mentions: user only; strips `@everyone`, `@here`, role pings. 30s cooldown |
| `random_member <@member\|@role>` | — | Everyone | Pick a random member (from role members if a role is given) |
| `lunch [budget] [chay]` | `antrua`, `what_should_i_have_lunch_today` | Everyone | Open an owner-only lunch picker with budget and vegetarian filters, a Genshin wish GIF, and a food-image reveal; 3s command cooldown |
| `save_image <collection> [key value ...]` | — | Manage Messages | Store Discord attachment references and optional metadata in MongoDB (`images`) |

**Module:** `cogs.utils.*`

`softotp` proves Discord account ownership when a member fills a Google Form.
The member types the form's challenge (one token, 1–64 characters, no spaces;
`123456` and `jd3s1s` therefore mint different codes) and receives a
opaque `tfotp1.<key-id>.<unix>.<8-character>` OTP. The HMAC binds that key
version and issue time. Changing the active content-verification key ID
invalidates every outstanding Soft OTP even if old keys remain for card/quote
proofs. The token does not contain a Discord user ID;
identity is stored privately in `softotp_issuances` when the member runs `get`,
then revealed only by a successful staff `verify`. Do not trust a Discord ID
typed on the Google Form. Paste the entire token into the form. The same
challenge always yields the same code until the signing key is removed.
`softotp` with no subcommand replies with the spoilered notice
"Chỉ bạn thấy bảng này." and the Discord panel: everyone who opened it can get
an OTP privately; Administrator or Manage Server also get Verify. Prefer
selecting the member named on the form so a mistyped OTP that belongs to
someone else is rejected instead of attaching the row to the wrong account. Prefix `get` sends the OTP by DM and never prints it in the
channel; closed DMs fall back to a private reveal-button reply. Prefix `verify`
reports in the current channel, so staff should run it in a staff channel.
Verify is a hashed lookup plus HMAC check, never a guild member scan, so
guessed IDs cannot be used to spam-walk the server. Soft OTP reuses the
content-verification HMAC keys with a separate domain.

`lunch` opens a filter panel in servers or DMs. The defaults are an unlimited
budget and all dishes. Choose a budget preset (35, 50, 75, 100, 150, or 200
thousand VND), unlimited, or enter a custom amount; choose all dishes or `chay`
(vegetarian). Optional command arguments prefill these controls: `lunch 50`,
`lunch 50k chay`, and `lunch CHAY 50` are supported. A budget is a positive
integer in **thousands of VND**, optionally followed by `k`; its position and
the case of `chay` do not matter.

**Quay món** uniformly selects an eligible dish, shows a Genshin wish animation,
then reveals its image, name, description, estimated price, and a playful quip.
Blue (up to 65k), purple (over 65k through 130k), and gold (over 130k) animations
are cosmetic price bands and do not change selection odds. **Đổi món** keeps
the filters and avoids the current dish when another match exists;
**Đổi bộ lọc** returns to the controls. Empty matches cannot be rolled. Only
the opener can use the panel, controls expire after 180 seconds of inactivity,
and each user can have only one roll running at a time.

The food catalog is bundled from
[truanayangi's foods.ts](https://github.com/truanayangi-com/truanayangi/blob/main/src/lib/foods.ts),
with 24 local additions for **152 dishes**, including **16 vegetarian options**.
The extra catalog includes cao lầu, bún thang, cơm hến, bánh khọt, bánh chưng chay,
masala dosa, and more, with matching generated illustrations and estimated prices.
Food images and wish GIFs are bundled under `assets/lunch/`. Lunch requires no
MongoDB collection, external food API, or runtime media download; prices are
estimates from the bundled catalog.

---

## Moderation

Commands with a direct form use the same permission, hierarchy, validation,
and audit checks as the UI. `!tf purge 5` deletes the five latest messages before
the command. `!tf purge` opens the form.
Argument-free replies keep the guided member workflow. Commands requiring a
value (such as timeout minutes, a nickname, or a role) open the UI when it is
omitted. Reply workflows take only the command name. A reason supplied with
`ban @user` or `kick @user` appears in the reason picker.

### Member actions

| Command | Access | Description |
| --- | --- | --- |
| `kick [@user] [reason]` | Kick Members | Mention a member or reply to their message to choose a reason and confirm the kick. Records a case on success |
| `ban [@user] [reason]` | Ban Members | Mention a member or reply to their message to choose a 0–168-hour message deletion window and reason, then confirm the ban. Records a case on success |
| `unban <user_id\|@user> [reason]` | Ban Members | Explicit ID/mention unbans immediately without a reinvite. Argument-free reply opens the optional unique one-use 7-day reinvite, reason, and confirmation UI. Reinviting requires moderator and bot Create Invite in a public rules/welcome/system/command channel; the invite is DMed or returned privately. Records case |
| `softban [@user] [reason]` | Ban Members | Explicit member immediately replaces eligible roles with Tù ngay; argument-free reply opens UI; stores previous roles and records case |
| `unsoftban [@user] [reason]` | Ban Members | Explicit member immediately restores saved roles; argument-free reply opens UI; records case |
| `mute [@user] [reason]` | Manage Roles | Explicit member immediately assigns Muted; argument-free reply opens UI; records case |
| `unmute [@user] [reason]` | Manage Roles | Explicit member immediately removes Muted; argument-free reply opens UI; records case |
| `timeout [@user] [minutes] [reason]` | Moderate Members | Member plus 1–40,320 minutes applies immediately; omitted minutes or argument-free reply opens UI; records case |
| `untimeout [@user] [reason]` | Moderate Members | Explicit member immediately clears timeout; argument-free reply opens UI; records case |
| `warn [@user] [reason]` | Manage Messages | Explicit member immediately stores the warning and case; argument-free reply opens UI |
| `check_warn [@user]` | Everyone (guild) | Recent warnings (default: self) |
| `nickchange [@user] [new_nick]` | Manage Nicknames | Member plus nickname applies immediately; omitted nickname or argument-free reply opens nickname, reason, and confirmation UI |
| `roleroll [@user] [role_name]` | Manage Roles | Member plus role name assigns immediately; omitted role or argument-free reply opens role, reason, and confirmation UI |
| `roleunroll [@user] [role_name]` | Manage Roles | Member plus role name removes immediately; omitted role or argument-free reply opens role, reason, and confirmation UI |
| `rolecopy [@source] [@target] [reason]` | Manage Roles | Both members copies eligible roles immediately. Argument-free reply to the destination opens source selection and confirmation of the frozen role table. Completed replies list roles actually copied |

### Messages & channel controls

| Command | Access | Description |
| --- | --- | --- |
| `purge [n]` | Manage Messages | Supplied count immediately deletes 1–1,000 latest messages before the invocation; omitted count opens the form and confirmation |
| `purge_user [@user] [n]` | Manage Messages | Member plus count immediately deletes 1–1,000 newest matching messages before the invocation, scanning at most 5,000 messages; omitted count or argument-free reply opens UI |
| `clean_before [days]` | Manage Messages | Supplied 1–3,650 days immediately deletes older messages before the invocation; omitted days opens the form and confirmation |
| `slowmode` | Everyone (guild) | Slowmode guide group |
| `slowmode check_bypass [@member]` | Everyone | Check channel permission overwrites |
| `slowmode immune [@member] [reason]` | Manage Roles | Explicit member immediately adds bypass, preserving unrelated overwrites; argument-free reply opens UI |
| `slowmode prominent [@member] [reason]` | Manage Roles | Explicit member immediately removes only the bypass overwrite; argument-free reply opens UI |

Successful `purge` and `purge_user` actions also delete the command message;
it does not count toward the requested number. Result notices disappear after
five seconds in both direct commands and UI confirmations.

### Cases

| Command | Access | Description |
| --- | --- | --- |
| `case` | Manage Messages | Usage guide |
| `case view <number>` | Manage Messages | View case by number |
| `case history @user [limit]` | Manage Messages | Last 1–10 cases for a member |
| `case edit <number> [reason]` | Manage Messages | Supplied reason updates immediately; omitted reason opens confirmation UI; refuses stale updates |
| `case status <number> [open\|resolved\|appealed\|void]` | Manage Messages | Supplied status updates immediately; omitted status opens confirmation UI; refuses stale updates |
| `case log_channel [#channel]` | Manage Guild | Set the case notification channel after checking bot send/embed access, or omit the channel to open selection and confirmation UI |

### Discord activity logs

`cogs.mod_logs.mod_logs` automatically records enabled guild activity in
MongoDB `mod_logs`. New message text, individual reactions, poll votes, and app
interactions are available in MongoDB for investigations. The configured staff
channel receives message changes, audit entries, bans, AutoMod actions, and
changes to server resources, members, and permissions.
Administrators select that channel with `!tf setting set_variable MOD_LOG_CHANNEL`.

| Command | Access | Description |
| --- | --- | --- |
| `mod_logs [on\|off]` | Administrator, guild only | Resume or pause MongoDB logs and staff posts for this guild. Omit the argument to see the status |

The switch applies immediately and persists across restarts.

Available events cover messages, pins, reactions, polls, typing, presence, guild changes,
channels and permission overwrites, threads, roles, members, bans, audit entries,
voice and stages, invites, scheduled events, AutoMod, integrations, webhooks,
emojis, stickers, soundboard, and guild application activity (interactions,
command permissions, and entitlements). Staff embeds use Vietnamese action
titles and clickable channel, member, and message references. Text edits show
before and after text when available. Embed changes and visibility changes have
their own titles. Bulk deletion embeds show the count and affected message IDs.
Permission changes list permission names, and audit entries show the moderator
and reason when Discord supplies them.

`DATABASE_EVENT_FLAGS` and `CHANNEL_EVENT_FLAGS` control routing for each
Gateway event. Restart after editing them. See [event flags](cogs/mod_logs/_event_flags.py)
and [moderation log setup](README.md#moderation-logs).

### Area 51 guard

| Command | Aliases | Access | Description |
| --- | --- | --- | --- |
| `area51_fire` | `area51_bump_now`, `area51_remind_now` | Administrator | Preview the configured destination and confirm sending an Area 51 warning |

**Background:** honeypot channel monitoring, cancel-ban UI, auto-prune, weekly reminder task. Configured via `AREA_51_CHANNEL_ID` / prune variables in Mongo settings.

### MrBeast photo-dump filter

| Command | Aliases | Access | Description |
| --- | --- | --- | --- |
| `scam_check` | `mrbeast` | Manage Messages | Reply to a message to inspect whether it is a 1–4 photo dump, how many times that same image set was posted in another channel during the 2-minute window, and any caption-scam signals. Does not delete or timeout |

**Background:** watches guild messages and edits. A near-empty 1–4 image message is a dump. Dumps count only when the file size and pixel size match and that set has already appeared in a different channel during the last two minutes. Same-channel repeats and different images stay watch-only. Matching dumps **1–4** are watch-only, so posting the same set to page-posting, paper-posting, and general does not warn. Dump **5** (and 6, if they cleared the previous warning) sends a public **Xác nhận** button the author must click within **30 seconds**; missing the click deletes the matching dumps, applies a **24-hour timeout**, and opens the staff panel. Dump **7** skips the button and timeouts immediately. Staff panel channel is this server's `MRBEAST_SCAM_ALERT_CHANNEL` (`setting set_variable MRBEAST_SCAM_ALERT_CHANNEL`), then a legacy shared value, then `case log_channel`. Buttons: Ban / Gỡ timeout / Giữ timeout. Ban is staff-only. Isolated caption scams that already match brand+prize+lure may still be deleted without a timeout. Webhooks are scanned. This bot and other bots are ignored. Members with Administrator or Manage Messages are ignored in production; development still scans them so the filter can be tried from a staff account. The same photo is recognized by file size and pixel size, so a large upload does not have to be downloaded. Logs: `mrbeast_scam_logs`, `mrbeast_scam_incidents`. The image identity stays in the two-minute memory window and is not written to MongoDB.

**Module:** `cogs.mod.*`

---

## Discipline (automatic)

No user command. On message, if content matches entries in `data/banned_word_list.txt`:

1. Log breach to `discipline_logs`
2. React ⚠️ and warn the author (violation count)
3. Delete the warning after a few seconds and delete the original message

**Module:** `cogs.discipline.discipline`

---

## Guild and shared settings

| Command | Access | Description |
| --- | --- | --- |
| `setting` | Administrator, guild only | Guild settings help |
| `setting set_variable <NAME>` | Administrator, guild only | Prompt for a guild value or a shared Mongo value |
| `setting get_variable <NAME>` | Administrator, guild only | Read a guild value or a shared Mongo value |

Guild names are `JOIN_CHANNEL`, `RULE_CHANNEL`, `ROLE_CHANNEL`, `BYE_CHANNEL`,
`WELCOME_GIF_URL`, `GOODBYE_GIF_URL`, `BANNED_GIF_URL`,
`MRBEAST_SCAM_ALERT_CHANNEL`, and `MOD_LOG_CHANNEL`. These `STRING` values are scoped
to the current guild and apply immediately. Their `(guild_id, name)` records are
cached in `bot.guild_vars[guild_id]`. Both moderation channel settings accept a
channel ID or mention. `MOD_LOG_CHANNEL` requires a same-server text channel
hidden from `@everyone` with bot view, send, and embed permissions. Missing or
invalid GIF overrides use bundled images. The same commands edit the shared settings in README,
including channels, roles, `BETA_ROLE_IDS`, Area 51 hours, move icons, and NSFW
GIF URL lists. Shared records have no `guild_id` and update `bot.global_vars`.
The reply tells the administrator to reload the cog when that feature reads the
value only at startup. Prompts accept `cancel` and expire after 120 seconds.
`.env` secrets are not accepted. See README for the announcement-only migration.

**Module:** `cogs.settings.variable_setting`

---

## Seasonal / one-shot

| Feature | Type | Description |
| --- | --- | --- |
| Lunar New Year 2026 | Message listener | During a fixed UTC window (2026-02-16–17), messages containing keywords like `năm mới`, `nmvv`, `2026`, or `new year` get a one-time personal greeting |
| New Year 2027 | Message listener | On January 1, 2027 (UTC+7), each user gets one greeting for a message containing `năm mới`, `nmvv`, `2027`, `new year`, `nam moi`, `cmnm`, `newyear`, `hny`, `giao thừa`, or `giao thua`. Receipts are stored in `happy_new_year_2027`. |

**Modules:** `cogs.happy_new_year.happy_lunar_new_year_2026`, `cogs.happy_new_year.happy_new_year_2027`

---

## Internal helpers (not loadable as cogs)

These modules support features but are not discovered as extensions (leading `_`):

| Module | Role |
| --- | --- |
| `cogs._beta_function` | `@BetaFunction` decorator and access checks |
| `cogs._feature_flags` | `DISABLED_COGS` pattern parsing |
| Underscore helpers in packages | Shared validation, case recording, meters, shop helpers, setup diagnostics, role colors |

---

## Quick index by prefix (flat list)

```
help, mod, nsfw
hello, invite, verify, role_exam, self_unverified, ping, beta_preview, server_stats, operation_dashboard, leave
bot_status, bot_status set, bot_status show, bot_status reset
setup, setup check
triggerreply, triggerreply add, triggerreply update, triggerreply list, triggerreply remove
afk, afk dynamic, afk time, afk clear, afk check
random_femboy, random_femboy list, random_femboy delete
daily, user_balance, user_transactions, add_tc, remove_tc, set_tc, check_tc
shop, shop buy, shop inventory, shop use, shop unequip, shop add_role, shop add_badge, shop add_custom_role, shop add_custom_room, shop remove
tutien, tutien batdau, tutien thucong, tutien huong, tutien dotpha,
tutien phai, tutien phai reset, tutien thienphu, tutien thienphu tang,
tutien dongphu, tutien dongphu nangcap, tutien choden, tutien mua, tutien kho,
tutien trangbi, tutien phanra, tutien luyen, tutien thiluyen,
tutien bicanh, tutien bicanh start, tutien bicanh claim, tutien bicanh cancel,
tutien doido, tutien doido mua, tutien doido ban,
tutien profile, tutien top, tutien riengtu
blackjack, poker, slot, flip_coin, sicbo
crocodile, crocodile challenge, crocodile fire
noitu, noitu status, noitu top, noitu hint, noitu end, noitu analyze
vtv, vtv status, vtv top, vtv next, vtv hint
gay, les, ship, penisize, titansize, aura, redflag, based, brainrot, clown, cope, cringe, delulu,
gyatt, ick, mainchar, npc, ohio, rizz, simp, skillissue, touchgrass, yapper,
femboycard, tarot, birthday, birthday set
kiss, hug, pat, slap, punch, hit, poke, cuddle, snuggle, boop, handhold, bonk, bite, stare, lick, smack, sniff, kidnap,
tickle, pinch, wave, blush, highfive, feed, wink,
avatar, server_avatar, propose, marriage, marriage help, marriage top, divorce, streak, streak top, rank, cat, dog, 36
r34, gbr, nsfwrule, bj, rj, hj, fj, aj, tj, spank, frot, fuck, cream, 3some, orgy, gangbang, ride, fingering, facesit, ranknsfw, mrank
locknsfw, unlocknsfw, verified, unverified
custom_role, update_custom_role, custom_room
jobremind, jobremind add
bedtime, bedtime add, bedtime remove, bedtime list
giveaway, giveaway settings, giveaway list, giveaway entries, giveaway end, giveaway reroll
vote, highlight, quote, hash_verify, softotp, softotp get, softotp verify, big_speaker, random_member, lunch, save_image, wrapped_2026
kick, ban, unban, softban, unsoftban, mute, unmute, timeout, untimeout, warn, check_warn, scam_check
nickchange, roleroll, roleunroll, rolecopy
purge, purge_user, clean_before
slowmode, slowmode check_bypass, slowmode immune, slowmode prominent
case, case view, case history, case edit, case status, case log_channel
area51_fire
setting, setting set_variable, setting get_variable, mod_logs
```

**Automatic features:** random bot activity rotation at random 5–15 minute intervals, paused while an Administrator's temporary `bot_status` override is active; welcome and differentiated leave/kick/ban announcements, AFK monitoring, banned-word discipline, booster unboost janitor, birthday announcements, job-reminder and bedtime-reminder loops, bedtime chat replies, giveaway/vote end scheduling, highlight posting when a SFW message reaches `HIGHLIGHT_THRESHOLD` unique non-bot 💀 (Discord-chat PNG to `HIGHLIGHT_CHANNEL`, at most one post per guild every `HIGHLIGHT_MIN_INTERVAL_SECONDS`; Vietnamese congrats reply on the source message; NSFW channels are ignored), Area 51 honeypot, MrBeast photo-dump warnings (same images in another channel; 5th dump / 30s click, 7th dump timeout) and staff decision panel, New Year greetings, word-game message handling. All departure variants use `BYE_CHANNEL`; View Audit Log permission is required to reliably distinguish kicks from voluntary leaves.

Use `highlight` with the configured bot prefix (for example, `!tfd highlight`)
to view the current requirements and destination channel, or a notice when no
channel is configured. The command reads the threshold and spacing used by the
automatic feature. Qualified messages wait for the guild's posting interval and
must still have enough reactions when posted; each source message is posted once.

Thirty seconds after startup (once Discord is ready), a cog reload, or each new
highlight, the bot sends **📺 Bạn muốn nổi tiếng? Bạn muốn lên TV? Hãy, chọn, nút, đúng! 👇**
with a **Click vào đây** button in the
highlight channel. Reconnects do not repeat the startup prompt. No new highlight
is needed for the startup prompt. Clicking it privately shows the
same current requirements as `highlight`. Posted buttons survive bot restarts;
pending 30-second prompts are cancelled on restart or cog reload. The delay is
controlled by `HIGHLIGHT_PROMPT_DELAY_SECONDS` in `_highlight_helpers.py`.
Before posting a replacement, the bot deletes its previous prompt, whose message
ID is saved per channel in `highlight_prompts` across restarts. It also removes
older copies found in the latest 100 channel messages, identified by the bot's
author ID and the requirements button. Highlight cards and other messages are
kept. The bot needs Read Message History in the highlight channel; if lookup or
deletion fails, it skips the new notice to avoid adding duplicates.

Highlight cards include message text, up to four gallery images, and up to four
embeds with their titles, descriptions, authors, fields, footers, images, and
thumbnails. Embed mentions resolve to cached member, role, and channel names;
missing references use an unknown-name label. Embed text supports bold, italic,
underline, strikethrough, inline/fenced code, and link labels. Code keeps its literal
contents and spacing. Meter blocks and rainbow flags render
without relying on system fonts. Messages containing only an image or embed are
supported. Link previews
use the image Discord supplies; videos and GIFs appear as static image previews
when available. The gallery selects from the first four image attachments and
image-only embeds. Uploaded or pasted images appear below the source message's
caption, or on their own when it has no text. Extensionless uploads can use
Discord's image dimensions for detection. Long content is truncated to fit the
card. Image downloads are limited to 8 MiB each; embed images use Discord's CDN or
media proxy. If the original attachment cannot be downloaded or exceeds the
limit, its cached Discord preview is tried with the same download limit. Unavailable,
oversized, or unreadable media is skipped while remaining text and media still
render. No post is sent if nothing renderable remains. Threshold and spacing knobs
live in `cogs/utils/_highlight_helpers.py`.

Bot status data uses `type` + `think` for `CUSTOM` entries. All other activity types use `type` + `text` so their action-card text remains prominent.
Temporary Administrator overrides use the same activity rendering without modifying
the status data file or creating MongoDB records.

---

## Keeping this file up to date

When you add or remove a command:

1. Update the relevant section and the flat index.
2. If structure or ownership of modules changes, also update `CODEBASE.md`.
3. Prefer documenting the public `name=` / aliases / permission checks from the cog, not private helper functions.
)
