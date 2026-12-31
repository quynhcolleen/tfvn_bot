# TFVN Bot

TFVN Bot is a Vietnamese-first Discord community bot built for **Trap & Femboy VN**. It brings moderation, member onboarding, reminders, booster perks, persistent giveaways, social commands, an in-server economy, and Vietnamese word games into one modular `discord.py` application.

The bot uses prefix commands (the default prefix is `!tf `), stores persistent state in MongoDB, and organizes features as independently loaded cogs.

For a complete list of commands and automatic features, see [FUNCTIONS.md](FUNCTIONS.md).

> [!WARNING]
> This repository includes optional adult/NSFW cogs and third-party booru integrations. Only enable them for an adult community, keep them restricted to age-gated Discord channels, and follow Discord's rules and the upstream services' terms.

## Highlights

- **Community management:** welcome and differentiated leave/kick/ban announcements, verification, AFK tracking, birthdays, scheduled bedtime reminders, votes, and giveaways.
- **Moderation:** kick, ban/unban, soft-ban, mute, timeout, warnings, numbered audit cases, guild activity logs, message cleanup, slow mode, nickname/role tools, the Area 51 guard workflow, and a MrBeast photo-dump raid filter (the same images posted in another channel; 5th dump in two minutes: 30-second confirm button or 24-hour timeout; 7th dump: timeout immediately plus a private staff decision panel).
- **Booster perks:** custom roles and voice rooms, with automatic cleanup after a member stops boosting.
- **Games and economy:** the global, persistent Tiên Lộ AFK cultivation game, daily Trap Coins, an interactive role/badge/custom-role shop, transaction history, interactive Blackjack and five-card-draw Poker, persistent multiplayer Crocodile Dentist, slots, coin flips, Sic Bo, Vietnamese word chaining (`noitu`), and Vua Tiếng Việt (`vtv`).
- **Social and fun commands:** member interactions, pair streaks (mutual reply or shared voice), rankings, avatars, random members, community-themed cards, and a collection of playful “meter” commands.
- **Operations:** an Administrator dashboard for bot/server health, private Doctor diagnostics, guild command auditing, CSV export, and guarded log pruning, with private Bot owner panels for joined-server management and recent lifecycle history.
- **Optional age-restricted features:** NSFW interactions and Rule34/Gelbooru searches, guarded by Discord's NSFW channel setting.
- **Persistent state:** MongoDB-backed balances, cultivation profiles, interactions, pair streaks, Crocodile Dentist games, game context, reminders, settings, giveaways, booster resources, moderation data, signed content proofs, guild command audit logs, and append-only bot lifecycle events.

## How it works

`main.py` creates the Discord bot, enables the member and message-content intents, loads static datasets from `data/`, and connects the cogs to the MongoDB database created in `db.py`.

Cog loading depends on `ENVIRONMENT`:

- `production` scans `cogs/` recursively and attempts to load every Python module whose filename does not start with `_`.
- `development` loads only the dotted module paths listed in the ignored `dev_cogs.txt` file. Wildcards such as `cogs.mod.*` are supported.

`DISABLED_COGS` accepts comma-separated dotted paths or wildcard patterns and
skips matching extensions before import.

The settings cog loads first when present. It loads announcement and moderation channel settings into `bot.guild_vars[guild_id]` and retains the flat `bot.global_vars` cache for shared configuration. Cogs resolve guild settings for the current server at use time. Extension startup failures are reported without stopping the remaining cogs.

## Requirements

- Python 3.11 (the version used by the Docker image)
- A Discord application and bot token
- A reachable, credentialed MongoDB deployment
- Optional Rule34 and Gelbooru API credentials if those cogs are enabled

In the Discord Developer Portal, enable these privileged gateway intents for the bot:

- **Server Members Intent**
- **Message Content Intent**

The bot also needs the Discord permissions used by the cogs you enable. For example, moderation and booster features require permissions such as Manage Messages, Manage Roles, Manage Channels, Create Invite, Moderate Members, Kick Members, Ban Members, or View Audit Log. View Audit Log lets departure announcements distinguish moderator kicks from members leaving voluntarily. Optional unban reinvites use a public rules, welcome, system, or command channel and require both the moderator and bot to have Create Invite there.

## Local development

### 1. Clone and install

```powershell
git clone https://github.com/quynhcolleen/tfvn_bot.git
cd tfvn_bot
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

On macOS or Linux, activate the environment with `source venv/bin/activate` instead.

### 2. Configure the environment

Create a `.env` file in the repository root:

```dotenv
DISCORD_TOKEN=replace_with_your_bot_token
ENVIRONMENT=development
COMMAND_PREFIX="!tf "

DB_METHOD=mongodb
DB_USERNAME=tfvn_bot
DB_PASSWORD=replace_with_a_strong_password
DB_HOST=localhost:27017
DB_NAME=tfvn_bot

# Required by femboy-card, quote proofs, and Soft OTP
CONTENT_VERIFICATION_ACTIVE_KEY_ID=2026-08
CONTENT_VERIFICATION_KEYS_JSON={"2026-08":"replace_with_32_byte_base64url_key"}

# Optional feature controls
DISABLED_COGS=

# Used by cogs.general when that cog is enabled
INVITE_LINK=https://discord.com/oauth2/authorize?...
VERIFY_CHANNEL=123456789012345678
```

`db.py` constructs the connection as:

```text
DB_METHOD://DB_USERNAME:DB_PASSWORD@DB_HOST/?retryWrites=true&w=majority
```

Include the port in `DB_HOST`; the current connection builder does not read `DB_PORT`. Keep `.env` and `.env.prod` private—they are already ignored by Git.

Generate each content-verification key with:

```powershell
python -c "import base64,secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip('='))"
```

Use that output only as the JSON value; never reuse `DISCORD_TOKEN` or a database
password. New cards, quotes, and Soft OTP codes fail closed when the keyring is missing or invalid.
For rotation, add a new key ID, keep old key IDs in the JSON so existing proofs
remain verifiable, then change `CONTENT_VERIFICATION_ACTIVE_KEY_ID` to the new ID.
Use a different keyring for every bot deployment (for example development and
production); instances that share an HMAC key can validate and mint each other's
proofs.

Internally, proofs use a `tfv1.<key-id>.<claims>.<signature>` token. New cards and
quotes display only a 31-character `tfp1_<reference>` code; the signed token remains
hidden in MongoDB. `hash_verify` resolves that exact reference, authenticates the
hidden token, requires its signed ID to match the record ID, and then compares the
saved snapshot with the signed digest. Full `tfv1` tokens remain accepted for older
messages. A short reference is intentionally not a self-contained proof and needs
MongoDB, but a database-only writer still cannot mint, redirect, or alter a valid
result without the HMAC key. The signed claims bind the proof type, guild, issuer,
source IDs, issue times, salt, and digest of the complete private snapshot; quote
text stays out of the readable token. This is bot-verifiable HMAC—not an
independently verifiable public-key signature—and it authenticates recorded
member/role facts or quote text used by the bot rather than screenshot/PNG pixels,
avatars, attachments, or embeds.

Feature controls:

| Variable | Behavior |
| --- | --- |
| `DISABLED_COGS` | Comma-separated module patterns, such as `cogs.nsfw.*` |

### Role-gated Beta command decorator

Import `BetaFunction` and place it directly above a command callback:

```python
from discord.ext import commands

from cogs._beta_function import BetaFunction


@commands.command(name="new_preview")
@BetaFunction
async def new_preview(ctx: commands.Context) -> None:
    await ctx.send("This Beta function is enabled.")
```

The callback is loaded with the normal bot, but runs only when the member has at
least one role configured by the legacy `BETA_ROLE_IDS` array in MongoDB
`global_variables`. The announcement settings commands do not manage this array.
This setting is read only from MongoDB; `.env` role values
are ignored. Denied checks receive a safe message instead of running the
callback. The shipped `!tf beta_preview` command can verify the configuration.

### 3. Select development cogs

Create `dev_cogs.txt` with a small startup profile:

```text
cogs.settings.variable_setting
cogs.general
cogs.help
cogs.operation.heartbeat
```

Add one dotted module path per line as you work. For example, `cogs.mod.*` loads every public module under `cogs/mod/`.
The profile supports blank lines, comments, explicit modules, and `.*`
wildcards.

Include `cogs.settings.variable_setting` when enabling features that use MongoDB
global variables, including `cogs.utils.highlight`. The loader moves the settings
cog to the front only when it is listed in the profile. Without it, highlights
cannot read `HIGHLIGHT_CHANNEL` and qualified messages remain pending; startup and
posting warnings in `bot.log` identify the missing configuration.

For Tiên Lộ development, also load `cogs.cultivation.cultivation` together with
the account cogs used to view and earn Trap Coin.

### 4. Run the bot

```powershell
python main.py
```

When startup succeeds, the console prints `Bot is ready!`. Runtime output is also appended to `bot.log`.

## Guild and shared settings

The settings commands configure welcome and leave/kick/ban announcements,
the MrBeast alert channel, and the moderation log channel for the current server.
With `cogs.settings.variable_setting` loaded, an administrator can set or read a value.

```text
!tf setting set_variable JOIN_CHANNEL
!tf setting get_variable JOIN_CHANNEL
!tf setting set_variable MRBEAST_SCAM_ALERT_CHANNEL
!tf setting set_variable MOD_LOG_CHANNEL
```

The set command prompts directly for the value. Guild settings are stored as a
`STRING`. Both commands require Administrator and cannot be used in DMs.
Guild values use the current server's ID and apply immediately. Prompts expire
after 120 seconds. Enter `cancel` to stop. `MRBEAST_SCAM_ALERT_CHANNEL` and
`MOD_LOG_CHANNEL` accept a channel ID or a channel mention and store the ID. The
same commands edit the shared Mongo settings in the table below. Shared rows
apply to every server and omit the `guild_id` field. `.env` values, tokens, and
API keys are not editable here.

Guild settings use `{guild_id, name, type, value}` with a unique
`(guild_id, name)` index, cached in `bot.guild_vars[guild_id][name]`. Announcement
lookups never fall back to legacy shared channel IDs. Existing unscoped feature
records continue to load into the flat `bot.global_vars[name]` cache for
compatibility. The MrBeast alert channel is the exception among guild
settings: a guild value replaces the legacy shared channel for that server only.
The shared settings below can be read and written with the same commands. A
channel or role value accepts an ID or mention. Lists accept IDs separated by
spaces or commas. Settings read only when a cog loads need a cog reload or bot
restart; the command says so. Live settings apply immediately.

| Guild setting variables | Type |
| --- | --- |
| `JOIN_CHANNEL`, `RULE_CHANNEL`, `ROLE_CHANNEL`, `BYE_CHANNEL` | `STRING` |
| `WELCOME_GIF_URL`, `GOODBYE_GIF_URL`, `BANNED_GIF_URL` | `STRING` |
| `MRBEAST_SCAM_ALERT_CHANNEL` | `STRING` channel ID |
| `MOD_LOG_CHANNEL` | `STRING` channel ID, private staff text channel |

Welcome messages require `JOIN_CHANNEL`, `RULE_CHANNEL`, and `ROLE_CHANNEL` to
point to channels in that server. Departure messages require `BYE_CHANNEL`.
GIF overrides are optional HTTP(S) URLs; missing or invalid values use bundled
images. These keys are read from MongoDB, not from same-named `.env` entries.
Other features keep their existing configuration. `INVITE_LINK` and
`VERIFY_CHANNEL` still use `.env`.

When upgrading an existing deployment, stop the old bot, copy your legacy settings
for announcements to the intended server, then start the updated bot. Replace `123456789012345678`
with your server ID (Discord Developer Mode → right-click server → Copy Server ID):

```powershell
python scripts/migrate_guild_variables.py --guild-id 123456789012345678
python scripts/migrate_guild_variables.py --guild-id 123456789012345678 --apply
```

The first command previews counts without writing. `--apply` copies missing
announcement values only, preserves existing guild settings, and retains source
records. It does not import `.env`. Both commands are safe to rerun. Restart the
bot or reload the settings cog after running the migration. No migration runs
automatically.

Existing feature configuration remains compatible with the flat cache:

| Feature | Shared MongoDB variables | Type |
| --- | --- | --- |
| Birthday announcements | `BIRTHDAY_CHANNEL` | `STRING` |
| Chat highlights | `HIGHLIGHT_CHANNEL` | `STRING` |
| Word games | `WORD_CONNECT_GAMES_CHANNELS`, `VIETNAMESE_KING_GAMES_CHANNELS` | `ARRAY` |
| Verification | `FALLEN_FEMBOY_ROLE_ID` | `STRING` |
| Booster placement | `BOOSTER_CUSTOM_ROLE_ANCHOR_ID`, `BOOSTER_CUSTOM_VOICE_CATEGORY_ID` | `STRING` |
| Area 51 guard | `AREA_51_CHANNEL_ID`, `AREA_51_PRUNE_HOURS` | `STRING` |
| Beta command access | `BETA_ROLE_IDS` | `ARRAY` |
| NSFW role controls | `KING_ROLE_ID`, `QUEEN_ROLE_ID` | `STRING` |
| NSFW interaction media | `BLOWJOB_GIFS`, `HANDJOB_GIFS`, `FOOTJOB_GIFS`, `ASSJOB_GIFS`, `THIGHJOB_GIFS`, `SPANK_GIFS`, `RIMJOB_GIFS`, `FROTTING_GIFS`, `FUCKING_GIFS`, `CREAMPIE_GIFS`, `THREESOME_GIFS`, `ORGY_GIFS`, `GANGBANG_GIFS`, `FINGERING_GIFS`, `RIDE_GIFS`, `FACESIT_GIFS` | `ARRAY` |
| Word-chain move icons | `BRILLIANT_MOVE_ICON`, `GREAT_MOVE_ICON`, `GOOD_MOVE_ICON`, `FORCED_MOVE_ICON`, `MISS_MOVE_ICON`, `BLUNDER_MOVE_ICON` | `STRING` |

NSFW interaction commands load those GIF arrays from MongoDB at cog load, not from `assets/nsfw_gifs.py` at runtime. From the repository root, with `.env` Mongo settings available, seed any missing arrays from the file:

```powershell
python scripts/migrate_nsfw_gifs.py
```

Replace pools that already exist (needed after adding or expanding `GANGBANG_GIFS`, `FINGERING_GIFS`, `RIDE_GIFS`, or `FACESIT_GIFS`):

```powershell
python scripts/migrate_nsfw_gifs.py --overwrite
```

`ORGY_GIFS` is not in that seed file.
Restart the bot after running the seed script, or reload the settings cog followed
by `cogs.interaction.nsfw_interaction`.

The booster role anchor is optional. When `BOOSTER_CUSTOM_ROLE_ANCHOR_ID` is set, a new booster or shop custom role is given that role's position so it sorts directly underneath. Without it, Discord keeps the custom role at its default position. `BOOSTER_CUSTOM_VOICE_CATEGORY_ID` is required for custom rooms so their private category placement and permission overwrites are deterministic. The word-chain move icons also have built-in emoji defaults.

Voluntary-leave, kick, and ban announcements all use `BYE_CHANNEL`. Give the bot
View Audit Log permission so it can reliably identify kicks; without that permission,
an unverified removal falls back to a generic departure announcement.

The shop and moderation cases keep guild-specific configuration in their own
MongoDB collections. Configure them with their admin
commands rather than `setting set_variable`:

| System | Initial configuration |
| --- | --- |
| Moderation cases | `!tf case log_channel #mod-log` |
| MrBeast photo-dump alerts | `setting set_variable MRBEAST_SCAM_ALERT_CHANNEL`. A legacy shared value is used when this server has no channel, then `case log_channel` |
| Shop | Add a role, badge, or custom-role listing; no separate setup command is required |

The role exam uses the repository file `data/role_exam.json` instead of MongoDB.
Use JSON `null` for `role_id` to leave the reward unconfigured. After replacing
all 20 placeholder questions and answers, set it to the reward role's decimal ID
as a JSON string (for example, `"123456789012345678"`). Set `required_percent` to an integer from
1 through 100. The reward role must not grant privileged permissions and must be
below both the invoking staff member and the bot in the Discord role hierarchy.
Restart the bot or reload the role-exam cog after every file change.

### Optional booru API configuration

The `r34` and `gbr` cogs read their credentials from `.env`:

| Integration | Variables |
| --- | --- |
| Rule34 | `RULE34_API_URL`, `RULE34_API_KEY`, `RULE34_USER_ID`, `SECOND_RULE34_API_KEY`, `RULE34_SECOND_USER_ID` |
| Gelbooru | `GELBOORU_API_URL`, `GELBOORU_API_KEY`, `GELBOORU_USER_ID`, `SECOND_GELBOORU_API_KEY`, `GELBOORU_SECOND_USER_ID` |

The current implementation alternates between its primary and secondary credential pairs, so configure both pairs for reliable requests.

## Command overview

Commands are invoked with `COMMAND_PREFIX`. With the default prefix, `!tf help [topic]`
opens the bot's full command catalog split into overview, community, economy,
Tiên Lộ, games, fun/social, utilities/booster, automatic features, and moderation topics.
The catalog remains complete in partial development profiles; individual commands
still depend on loaded cogs, configuration, and Discord permissions. Only the NSFW
topic is hidden outside NSFW-marked channels. `!tf mod` and `!tf nsfw` open the same
menu focused on their respective topics.

| Area | Representative commands |
| --- | --- |
| General | `help [topic]`, `hello`, `invite`, `verify`, `role_exam @user`, `self_unverified`, `ping`, `server_stats` |
| Community | `afk`, `jobremind add`, `bedtime`, `bedtime add @member <bedtime_HH:MM> <wake_HH:MM> #channel`, `birthday`, `vote`, `giveaway` |
| Economy and games | `daily`, `user_balance`, `user_transactions`, `shop`, `blackjack`, `poker`, `crocodile challenge`, `slot`, `flip_coin`, `sicbo`, `noitu`, `vtv` |
| Tiên Lộ | `tutien`, `tutien thucong`, `tutien dotpha`, `tutien bicanh`, `tutien thiluyen`, `tutien doido` |
| Moderation | `kick`, `ban`, `unban`, `softban`, `mute`, `timeout`, `warn`, `case`, `purge`, `slowmode`, `verified` |
| Operations | `ping`, `server_stats`, `operation_dashboard`, `bot_status`, `setup check` |
| Utilities | `quote`, `hash_verify`, `softotp`, `big_speaker`, `random_member`, `lunch` |
| Booster tools | `custom_role`, `update_custom_role`, `custom_room` |
| Social and fun | `kiss`, `hug`, `pat`, `avatar`, `quote`, `rank`, `ship`, `aura`, `redflag`, configurable `triggerreply`, and other meter commands |
| Automatic features | Welcome and leave/kick/ban announcements, guild activity logs, AFK monitoring, job and bedtime reminders, bedtime chat replies, content filtering, scheduled cleanup, and persistent interaction handling |
| Optional NSFW | `nsfw`, `r34`, `gbr`, NSFW interactions, rankings, and role-based locks |

This table is only an overview. The in-Discord dropdown and [FUNCTIONS.md](FUNCTIONS.md)
provide the complete user-facing catalog; each module under `cogs/` remains the
implementation source of truth.

Several moderation commands offer direct argument forms alongside the UI.
`!tf purge 5` immediately deletes the five latest messages before the command,
while `!tf purge` opens the count form and confirmation. Other direct forms,
such as `!tf timeout @member 10` and `!tf nickchange @member New Name`, also run
directly. Omitting a required value or using an argument-free member reply keeps
the guided workflow. Ban and kick always require confirmation for mentions and
replies.

## Community systems

### Wrapped 2026

`wrapped_2026` posts the first of fourteen portrait PNG cards directly in the
current channel. With `COMMAND_PREFIX="!tfd "`, members type `!tfd wrapped_2026`.
Anyone who can see that channel can read the current card. The requester uses
**Trước** and **Sau** to change the page for everyone. Grant the bot **Embed
Links** and **Attach Files** to show the PNG cards. The recap uses text if
rendering fails or either permission is unavailable. The
`wrapped_2026_members` collection in the MongoDB database configured by `DB_NAME`
holds member recaps and each guild's active publication. The data lake supplies
the aggregate rows.

Schedule one lake job per guild at **00:00 UTC (07:00 Vietnam time)** on December
1–31, 2026 and January 1, 2027. Wait for the lake's complete-coverage watermark
before building. Retry failed or late jobs with the intended cutoff. The bot
keeps serving the last successful snapshot during delays and marks the December
31 cutoff as final. No further scheduled runs are needed after the final publish.

In the lake, save or stream UTF-8 NDJSON with one JSON message document per
line. The builder uses `guild_id`, `id`, `channel_id`, `timestamp` with UTC
offset, `type`, `author.id`, `author.bot` when present, and optional `webhook_id`
and `flags`.
The builder also accepts archived records with `message_id`, `author_id`, and
`reply_to`, including MongoDB Extended JSON `$numberLong` IDs and `$date`
timestamps. Use a human-message archive if it lacks author bot and webhook
metadata. Both formats use original send dates within the 2026 Vietnam calendar.

For example, one line of `messages.ndjson` can contain this archived message.

```json
{"guild_id":{"$numberLong":"123456789012345678"},"message_id":{"$numberLong":"1567051200000000001"},"author_id":{"$numberLong":"345678901234567890"},"channel_id":{"$numberLong":"234567890123456789"},"timestamp":{"$date":"2026-12-05T12:00:00.000Z"},"reply_to":null,"content":"Chào mọi người 👋","attachments":[]}
```

For the longest-message page, the builder uses `content_length` when present.
Supply it as a nonnegative integer counting Unicode code points. When that
field is absent, the builder counts the Discord message's `content` string if
available. The ranking includes messages with a positive known length.
For **Ảnh đã gửi**, supply a nonnegative integer `photo_count` on each message or
keep its Discord `attachments` array, including empty arrays. The builder prefers
the explicit count. For an attachment, it checks `content_type` for `image/*`
and falls back to a common image filename extension when the type is missing
or generic. Each image attachment counts separately, including uploaded GIFs.
Links, embeds, and stickers are excluded.

The reply count uses `reply_to` in archive records or the Discord reply type.
To rank reply partners, the builder resolves the referenced message from the
same guild and reporting period in the input. Unresolved and self-replies still
count as replies. The emoji ranking reads `content` in the lake, including
Unicode and Discord custom emoji. Keep message text in the lake and publish
only the counts, emoji tokens, and partner IDs.

Use `--assume-guild-for-missing` only when the upstream export is already
scoped to the requested guild.
Pass `--eligible-channel-id` once per admin-approved public, non-NSFW text
channel. With no approved IDs, the recap has no channel rankings.

Run the builder from the repository root on the lake host where the archive is
available. Pass the verified, inclusive archive coverage as Vietnam calendar
dates. The archive must cover January 1 through the requested recap cutoff.
This example builds through December 7, 2026.

```bash
python -m scripts.build_wrapped_2026 messages.ndjson \
  --guild-id 123456789012345678 --data-through 2026-12-07 \
  --coverage-start 2026-01-01 --coverage-through 2026-12-07 \
  --eligible-channel-id 234567890123456789 --output wrapped-batch.json
```

Omit `--data-through` for yesterday in Vietnam time, capped at December 31,
2026. Pass an explicit cutoff when replaying a run. With `--output` omitted,
the builder writes the aggregate batch to standard output.

The batch has `guild_id`, inclusive `data_through`, and `members`. Each member
row has `member_id`, `message_count`, `active_days`, `first_active_date`,
`last_active_date`, `longest_streak_days`, `monthly_counts` (12, January first),
`weekday_counts` (7, Monday first), `busiest_hour` (0–23), `peak_date`,
`peak_count`, and `top_channels` (up to three `{channel_id, count}` entries).
The optional `longest_messages` array holds up to three entries with
`message_id`, `channel_id`, `character_count`, and `sent_date` in Vietnam time.
Sort by descending `character_count`, with the smaller `message_id` first on
ties. A missing or empty array displays an empty **Tin nhắn dài nhất** page.
The optional member `photo_count` is the total image attachment count. The
builder omits it if any qualifying message has unknown attachment data.
**Ảnh đã gửi** displays `0` for a known zero and shows that data is unavailable
when the field is absent, including in older snapshots.
The optional `reply_count` is the number of replies sent. `top_emojis` holds up
to three `{emoji, count}` entries and is omitted when content is incomplete.
`top_reply_partners` holds up to three `{member_id, count}` entries. Both arrays
sort by descending count, with the emoji token or numeric member ID first on
ties. Only current guild members appear on the partner card.

For **Bạn đã viết bao nhiêu?**, the builder calculates three member totals
across all qualifying messages, counting each message ID once.

- `character_count` sums the same Unicode lengths used for the longest-message
  ranking, including whitespace. The bot estimates 2,000 characters per book page.
- `word_count` counts Unicode letter and number sequences, keeping internal
  apostrophes. It excludes URLs, Discord mentions, timestamps and custom emoji.
- `link_count` counts occurrences of HTTP, HTTPS and `www.` links in message text,
  including repeated links.

The builder prefers explicit nonnegative integer `content_length`, `word_count`
and `link_count` values on individual messages when available. It derives the
remaining counts from `content`. An empty string gives known zeroes. A missing
measurement on any qualifying message omits only that total for that member.

Use integer Discord IDs and `YYYY-MM-DD` dates. Omit members with zero qualifying
messages. The publisher validates the batch before writing any rows.

Move only `wrapped-batch.json` to the publisher if it runs on a separate host.
Validate the batch before publishing.

```bash
python -m scripts.publish_wrapped_2026 wrapped-batch.json
```

To publish, use the `DB_*` settings for the target MongoDB database and run
with `--apply`.

```bash
python -m scripts.publish_wrapped_2026 wrapped-batch.json --apply
```

The publisher advances the guild publication after staging all member rows.
Same-cutoff and older retries leave the active snapshot in place. Monitor the
job exit status and reported cutoff. Avoid pruning rows referenced by the
active pointer or a reader that started before a publish.

For a development-server check, load `cogs.wrapped_up.wrapped_2026` with
`cogs.help`. For a guild without a published snapshot, paste this single sample
document into `wrapped_2026_members` in the test database. Replace both ID
placeholders with the corresponding Discord IDs inside the `$numberLong` strings.
Use an importer that decodes MongoDB Extended JSON and verify that both stored
IDs have BSON type `Int64` (`Long`). If entering the fields in a database editor,
select `Int64` for each ID and enter only its digits.
The sample's `data_through` supplies the preview cutoff, and the automatic
publisher supplies a `run_id` only for scheduled batches.

```json
{
  "guild_id": { "$numberLong": "SERVER_ID" },
  "member_id": { "$numberLong": "USER_ID" },
  "data_through": "2026-12-07",
  "message_count": 780,
  "active_days": 123,
  "first_active_date": "2026-01-05",
  "last_active_date": "2026-12-07",
  "longest_streak_days": 12,
  "monthly_counts": [10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120],
  "weekday_counts": [90, 100, 110, 120, 130, 140, 90],
  "busiest_hour": 21,
  "peak_date": "2026-12-05",
  "peak_count": 38,
  "character_count": 124600,
  "word_count": 21302,
  "link_count": 83,
  "photo_count": 126,
  "reply_count": 238,
  "top_emojis": [
    { "emoji": "❤️", "count": 42 },
    { "emoji": "😂", "count": 31 },
    { "emoji": "🎉", "count": 19 }
  ],
  "top_reply_partners": [
    { "member_id": { "$numberLong": "345678901234567890" }, "count": 82 }
  ],
  "top_channels": [],
  "longest_messages": [
    {
      "message_id": { "$numberLong": "1567051200000000001" },
      "channel_id": { "$numberLong": "123456789012345678" },
      "character_count": 2000,
      "sent_date": "2026-12-05"
    },
    {
      "message_id": { "$numberLong": "1556179564032000002" },
      "channel_id": { "$numberLong": "123456789012345678" },
      "character_count": 1760,
      "sent_date": "2026-11-05"
    },
    {
      "message_id": { "$numberLong": "1544944300032000003" },
      "channel_id": { "$numberLong": "123456789012345678" },
      "character_count": 1420,
      "sent_date": "2026-10-05"
    }
  ]
}
```

Run Wrapped as the test member and confirm with a second account that both
accounts can see the card and only the requester can change it. Use **Trước**
and **Sau** to verify that each new card replaces the previous one in the same
message. **Tin nhắn dài nhất** shows the dates and
counts for these synthetic entries. Original message links appear for public,
non-NSFW text channels where the member has View Channel and Read Message
History. The sample also supplies counts for images, replies, and emoji.
Substitute a current guild member's ID to populate the reply partner card.
On the last card, check that 124,600 characters yield **Khoảng 62,3 trang sách**.
Add the optional fields to an existing mock row to populate the new cards.
A standalone row needs its own `data_through` and an omitted `run_id`. To test
scheduled updates, use the publisher to advance the test guild from a synthetic
preview to a synthetic final.

### Bedtime reminders

Administrators can assign one recurring bedtime to each member in a guild.
`!tf bedtime` opens an interactive panel (member select, channel select, time
modal, and paginated list). Prefix subcommands remain available:

```text
!tf bedtime
!tf bedtime add @member 23:00 07:00 #general
!tf bedtime list
!tf bedtime remove @member
!tf bedtime remove 123456789012345678
```

Times use fixed Vietnam time (UTC+7), accepting `H:MM` or `HH:MM`. At bedtime the
bot mentions the member once in the configured announcement channel. Until the
following wake time, every message that member sends anywhere in the guild gets a
mentioning bedtime reply in the same channel; there is no cooldown. Schedules
survive restarts in the guild-scoped `bedtime_reminders` MongoDB collection.
If a member leaves, administrators can remove the retained entry by the user ID
shown by `bedtime list`.

### Tiên Lộ cultivation game

Start a persistent profile and open its private dashboard with:

```text
!tf tutien batdau
!tf tutien
```

The dashboard is limited to the member who opened it and has panels for Cảnh giới,
Phái & Thiên phú, Chợ, Kho & Trang bị, and Tháp Thí Luyện & Bí Cảnh. Prefix
subcommands remain available as fallbacks.

Tiên Lộ calculates Bế Quan rewards from timestamps, so AFK progress survives bot
restarts without a scheduler. Players choose Cân Bằng, Tĩnh Tu, or Khai Khoáng;
advance from Phàm Nhân through Kim Đan; select Kiếm Tu, Thể Tu, or Đan Tu; allocate
talents; and improve a four-slot equipment set through a deterministic market,
crafting, expeditions, and the 30-floor Tháp Thí Luyện.

Use `!tf tutien thucong` to collect AFK resources, `!tf tutien dotpha` to advance,
and `!tf tutien bicanh start <linhduoc|cokhoang|yeuthuson> <2|4|8>` for an
expedition. Only one Bế Quan/Bí Cảnh session can run at once. Major breakthroughs
use visible soft pity and never destroy Tu Vi or equipment on failure.

Trap Coin exchange is deliberately limited and uses a spread: members may spend
up to 50 TC per week at 1 TC = 10 Linh Thạch, or receive at most 20 TC per week at
20 Linh Thạch = 1 TC. Limits reset Monday at 00:00 Asia/Ho_Chi_Minh. PvP, player
trading, Tông Môn, theft, and Booster/paid power are not part of this release.

At startup, the cultivation cog ensures `user_accounts.user_id` is unique. If
legacy duplicate account documents prevent that index, the cog logs the duplicate
IDs and stays disabled; it does not guess how to merge Trap Coin balances.

See [CULTIVATE_GAME_PLAN.md](CULTIVATE_GAME_PLAN.md) for the complete design and
[FUNCTIONS.md](FUNCTIONS.md) for every command.

### Crocodile Dentist

Create a guild challenge for one to four other members, optionally choosing
between 2 and 25 teeth (13 by default):

```text
!tf crocodile challenge @user1 @user2
!tf crocodile challenge 20 @user1 @user2 @user3
```

The host is confirmed automatically, and the challenge waits for every invitee
to accept or decline for up to five minutes. Declined and unanswered members are
removed, and the game starts only when at least one invitee accepts. Players then
press one unselected tooth per turn in host-first order. Safe teeth advance the
turn, while the one hidden dangerous tooth immediately makes that player lose and
everyone else win. Members may participate in multiple open games.

Pending and active state is authoritative in MongoDB's `crocodile_games`
collection, including confirmations, turns, selected teeth, and the hidden tooth,
so play can continue after a bot restart. Use `!tf crocodile` to list your newest
10 open games in the current server and `!tf crocodile fire <game_id>` as the host
to recreate the current panel; it supersedes the old panel without changing game
state or deadlines. Active games cancel after seven days without a valid tooth
press; firing a panel does not extend that deadline.

### Trap Coin shop

`!tf shop` opens an owner-locked interactive catalog. Members select an item,
confirm **Mua**, then **Dùng** to equip a badge, apply a purchased role, or
design a paid custom role or private voice room. Prefix subcommands remain as shortcuts.

Administrators add listings to the guild catalog:

```text
!tf shop add_role pink 100 @Pink A cosmetic pink role
!tf shop add_badge helper 250 Community Helper
!tf shop add_custom_role 5000 Role tùy chỉnh với tên và màu riêng
!tf shop add_custom_room 5000 Phòng voice riêng trong 30 ngày
```

The IDs `custom_role` and `custom_room` are reserved for 30-day rentals. Use
`shop buy <id>` to buy or renew and `shop use <id>` to create or edit the resource.
Payment starts the clock even before creation. Each renewal adds 30 days to the
remaining time, or starts 30 days from payment if already expired. Prices are
charged per purchase; there is no automatic renewal.

Members may have one personal role and one private room across booster and shop
perks. Paid time reserves that resource before creation. Rooms use
`BOOSTER_CUSTOM_VOICE_CATEGORY_ID` and require Manage Channels and Manage Roles
in the guild and category. They start private; editing preserves sharing settings.

The rental cogs delete expired resources on startup and every 60 seconds, retrying
failed Discord deletions. They must remain loaded for automatic cleanup. Leaving
deletes the Discord resource but keeps remaining paid time for recreation after
rejoining. Ordinary catalog roles, badges, and booster expiry rules stay unchanged.

Existing shop custom-role inventory without expiry receives one automatic 30-day
grace period on upgrade. The persisted `shop_migrations` marker prevents restarts
from extending it. Migration failures pause rental purchase/use and expiry cleanup
until a retry succeeds. Purchases use atomic balance debits, conditional renewal
updates, compensating refunds, and `transaction_logs` including the new expiry.

For development, load `cogs.economy.shop`, `cogs.economy.shop_custom_role`, and
`cogs.economy.shop_custom_room` with the settings cog. To verify expiry live, use a
disposable test member/resource and set only that test inventory row's `expires_at`
to a past UTC time with `expiry_cleanup_pending=true`; within a minute the resource
should be deleted, inventory retained, and another purchase should permit recreation.

### Moderation logs

`cogs.mod_logs.mod_logs` starts recording enabled guild Gateway events in the
MongoDB `mod_logs` collection as soon as it loads. MongoDB keeps new messages,
including their text, as well as reactions, poll votes, and app interactions
for investigations. The configured staff channel receives message edits and
deletions, audit entries, AutoMod actions, and changes to the server, its members,
and its permissions. Typing, presence, and technical sync events are off by default.

An Administrator can run `!tf setting set_variable MOD_LOG_CHANNEL` and reply
with a channel ID or mention. Choose a text channel in that server where
`@everyone` lacks View Channel and the bot has View Channel, Send Messages, and
Embed Links. The change applies immediately. The bot checks the destination
again before each send. `!tf setting get_variable MOD_LOG_CHANNEL` shows the
current value.

Administrators can pause this server's MongoDB moderation logs and staff posts
with `!tf mod_logs off`. Use `!tf mod_logs on` to resume logging
or `!tf mod_logs` to check its status. The setting takes effect immediately
and persists across restarts. Existing records are retained. Writes or posts
already in progress can finish.

Staff embeds show the action, channel, and members involved. Message edits
show the available before and after text. Permission changes use permission
names, and the **ID tham chiếu** field holds IDs for investigation notes.

Edit `DATABASE_EVENT_FLAGS` and `CHANNEL_EVENT_FLAGS` to control each event's
destinations independently. Restart the bot after editing the booleans. Both
maps use Discord Gateway event names such as `MESSAGE_UPDATE` and `PRESENCE_UPDATE`.
[Event flags](cogs/mod_logs/_event_flags.py) · [Discord Gateway events](https://docs.discord.com/developers/events/gateway-events#receive-events)

Coverage includes messages, pins, reactions, polls, typing, presence, guilds,
channels and permission overwrites, threads, roles, members, bans, audit log
entries, voice and stages, invites, scheduled events, AutoMod, integrations,
webhooks, emojis, stickers, soundboard, and guild interactions, command
permissions, and entitlements. Discord's intents and permissions determine
which events the bot can receive. Grant View Audit Log for moderator IDs and
reasons from Discord audit entries, Manage Server for AutoMod events, and Manage
Channels in channels where the bot should receive invite events.
[Discord Gateway intents](https://docs.discord.com/developers/events/gateway#list-of-intents) · [Discord audit log entries](https://docs.discord.com/developers/resources/audit-log#audit-log-entry-object)

To log presence, enable `PRESENCE_UPDATE` in at least one flag map and turn on
**Presence Intent** in the Discord Developer Portal. At startup the bot requests
the intent when a presence flag is on and its Discord application has the grant.
[Discord application flags](https://docs.discord.com/developers/resources/application#application-object-application-flags)

For development, use `ENVIRONMENT=development` with a test bot, a test database,
and these entries in `dev_cogs.txt`.

```text
cogs.settings.variable_setting
cogs.mod_logs.mod_logs
```

### Moderation cases

Successful ban, unban, kick, warn, timeout, mute, and soft-ban actions create a
guild-scoped numbered case. Moderators can use:

```text
!tf case view 12
!tf case history @member
!tf case edit 12 Updated reason
!tf case status 12 resolved
```

Reason and status edits retain an edit history. Status can be `open`,
`resolved`, `appealed`, or `void`.

Guided moderation workflows end with an explicit Yes/No confirmation.
Members can drop their own verified/NSFW-access role with `self_unverified`;
that command requires Yes/No confirmation, and cancel or timeout means they
must run it again. After they confirm, they have to ask staff (`verified`) to
get the role back.
Single-member actions can target a mention or the author of a same-channel reply;
reply mode is argument-free so malformed input cannot silently change the target.
When a moderator confirms a form, the bot checks permissions, hierarchy, target
state, and selected resources again before applying the action. Message cleanup
is anchored before the invocation so later UI/chat traffic does not change its scope.

The unban UI can optionally create a unique one-use invite valid for seven days.
The bot tries to DM it to the unbanned user and otherwise shows it privately to
the moderator for manual delivery. Reinviting is best-effort after the unban and
case are complete, so an invite-service failure never repeats the moderation action.

Run `!tf setup check` after configuration to inspect required environment settings,
enabled features, MongoDB connectivity, channel/role IDs, bot permissions, and role
hierarchy. It uses the same read-only diagnostics as the dashboard's Doctor panel.

Administrators can run `!tf operation_dashboard` for an interactive health dashboard without
changing the existing `!tf server_stats` report. The dashboard can browse recognized
guild command outcomes, export retained records as CSV, and prune old records after
confirmation. These records are guild-scoped in MongoDB's `operation_logs` collection;
direct messages and unknown commands are not retained.

**Nhật ký xác minh** on that dashboard shows which moderator granted the verified
role. Each new `verified @user` grant appends one row to `verification_logs`
with the moderator, member, role, channel, and command message. The same command
message cannot create a second row. Members who already have the role, failed
grants, `unverified`, and `self_unverified` are not recorded. The journal is
append-only, is not pruned with `operation_logs`, and is omitted from audit CSV
export. Older approvals from before this journal are not backfilled.

Click **🩺 Doctor** for a private Vietnamese report of current configuration and
permission problems, with suggested fixes. The report shows error/warning totals,
scan time, and five findings per page; Previous/Next and Refresh controls let the
opening administrator inspect and rerun the scan. Access is checked on every click
and the panel expires after 180 seconds. Doctor works without loading `setup_check`.
Checks apply to enabled features in the current server, including selected
extensions that failed to load; disabled features and known other-server targets
are skipped. Channel permission overrides are checked separately from server
permissions, and role hierarchy is checked only for roles the bot manages.
Missing optional settings do not produce warnings. The scan uses current process
environment and legacy shared configuration, flags settings that need a cog reload,
and does not reload `.env`, change settings, or store reports. Secrets and raw
exception messages are never included in diagnostics. MongoDB checks run in a
worker thread with a five-second deadline, so a database failure still leaves
other findings available. Doctor retains its legacy configuration checks and
does not inspect announcement overrides in `bot.guild_vars`. It does read this
server's `MRBEAST_SCAM_ALERT_CHANNEL` from `bot.guild_vars` before the legacy
shared value.

If the invoking Administrator is also the Bot owner, `operation_dashboard` adds private
panels for the bot's joined servers and lifecycle history. The server manager can
inspect every connected guild and confirm leaving a selected guild, but it cannot
leave the guild where the dashboard was opened. This restriction applies only to
the manager; the standalone `!tf leave` command is unchanged. The lifecycle panel
shows the latest 10 `initial_ready`, `reidentified`, and `resumed` events for the
current environment. Lifecycle events are append-only, retained indefinitely in
the global `bot_lifecycle_events` collection, and excluded from guild audit
browsing, CSV export, and pruning.

Administrators can open the bot-status setup panel with `!tf bot_status`. Choose
an activity type from the dropdown, then enter its text and duration in the form
(the duration starts at `1h`). The panel shows the current activity, rotation mode,
and temporary-status expiration. **Đổi ngẫu nhiên** ends the override immediately;
**Làm mới** updates the display; **Đóng** closes the controls.

Only the Administrator who opened a panel can use it, and every action rechecks
their current Administrator permission in that server. Controls expire after
three minutes; run the command again for a fresh panel. Closing or expiring the
panel does not cancel a temporary status. Prefix shortcuts remain available:

```text
!tf bot_status
!tf bot_status set PLAYING 2h Fortnite
!tf bot_status show
!tf bot_status reset
```

`bot_status show` sends a text summary and usage. Supported types are `PLAYING`,
`WATCHING`, `LISTENING`, `STREAMING`, `COMPETING`, and `CUSTOM`; `STREAMING` uses
the existing fixed stream URL. Durations are positive integers followed by `m`,
`h`, or `d`, from one minute through 24 hours (`30m`, `2h`, `1d`). Text must be
one nonempty line of up to 128 characters. The activity applies to the entire bot;
an Administrator in any joined server can replace or reset it. Setting and
resetting through the panel or prefix commands share a 10-second cooldown across
the bot. Random rotation pauses until
the timer ends or an Administrator resets it, then changes immediately and resumes
its usual 5–15 minute intervals. Overrides live only in memory and end on restart
or reload of `cogs.operation.bot_status`; no database configuration is needed.

## Docker

The Compose service builds the bot, reads `.env`, and runs it with a restart policy:

```powershell
docker compose up --build -d
docker compose logs -f bot
```

Python runs unbuffered in the container, so cog-load and ready lines appear in `docker compose logs` as they happen.

Stop it with:

```powershell
docker compose down
```

SIGINT and SIGTERM trigger graceful command draining. The bot immediately stops
admitting new prefix commands, tells later callers that shutdown is in progress,
waits for commands already running, and then closes Discord and flushes its
lifecycle recorder. Sending a second shutdown signal forces closure. Compose's
five-minute stop grace period gives active commands time to finish before Docker
terminates the container.

The Compose file does **not** start MongoDB, so `DB_HOST` must point to an existing deployment reachable from the container. The bot opens no inbound port; it connects outbound to Discord, MongoDB, and any enabled external APIs.

The GitHub Actions workflow also builds and publishes container images to GitHub Container Registry for configured branches and releases.

## Tests

Follow [HOW_TO_IMPLEMENT_FEATURE.md](HOW_TO_IMPLEMENT_FEATURE.md) when adding or
changing a feature. Install development dependencies from the repository root:

```powershell
python -m pip install -r requirements-dev.txt
```

During development, run only the affected tests, for example:

```powershell
python -m pytest test/test_highlight.py -k prompt -q
python -m pytest test/test_highlight.py -q
```

Run the full suite once implementation, tests, development checks, documentation,
and diff review are complete:

```powershell
python -m pytest
```

Use focused tests while fixing failures, then repeat the full run after fixes are
complete. Documentation-only and behavior-neutral copy edits need text/link/diff
checks and any affected existing tests instead of the full suite.

`pytest.ini` discovers `test/test_*.py`, including the existing `unittest` tests.
The manual `test/word_stardardlize.py` data utility is excluded. Tests mock external
services and do not need Discord tokens, MongoDB, or a `.env` file.

The standard-library runner remains available:

```powershell
python -m unittest discover -s test -p "test_*.py"
```

The automated tests cover cultivation calculations and state transitions, card-game
rules and wagers, persistent Crocodile Dentist and bedtime-reminder behavior, the
categorized help menu, meter formatting, quote-card rendering, cog flags, and
validation helpers used by the shop, cases, and setup diagnostics.

### Required PR check

`.github/workflows/tests.yml` runs the full suite with Python 3.11 on every pull
request, on pushes to `main`, `prod`, and `op/dockered`, and for merge queues. The
`pytest` check fails if a test fails, collection fails, or no tests are collected.

To block merging failing PRs, configure GitHub after pushing the workflow:

1. Let the workflow run once so GitHub can list the `pytest` check.
2. Open **Settings → Branches → Branch protection rules** and add or edit a rule
   for each target branch you want to protect (for example, `main` and `prod`).
3. Enable **Require a pull request before merging** and **Require status checks
   to pass before merging**, then select `pytest` from GitHub Actions.
4. Enable **Require branches to be up to date before merging** and **Do not allow
   bypassing the above settings**, then save the rule.

Branch protection is a GitHub repository setting; the workflow alone reports
failures but does not prevent merging. With the required check enabled, failing
PRs stay open and cannot merge until the check passes. See GitHub's
[required status check documentation](https://docs.github.com/en/pull-requests/reference/status-checks).

## Project structure

```text
tfvn_bot/
├── main.py                 # Bot startup, intents, data loading, and cog discovery
├── db.py                   # MongoDB client and database selection
├── dataloader.py           # JSON, text, line, and CSV data helpers
├── CULTIVATE_GAME_PLAN.md  # Tiên Lộ design and acceptance specification
├── cogs/                   # Discord commands, listeners, tasks, and UI views
│   ├── _beta_function.py   # Database-role guard for experimental commands
│   ├── _feature_flags.py   # Feature and cog disable flag parsing
│   ├── _hash_verification.py # Signed content-proof issuance and validation
│   ├── bedtime_remind/     # Persistent UTC+7 bedtime schedules, admin UI, and chat reminders
│   ├── settings/           # Mongo-backed runtime variables
│   ├── economy/            # Trap Coin shop hub, catalog products, and custom roles
│   ├── cultivation/        # Tiên Lộ progression, AFK calculations, PvE, and economy
│   ├── mod/                # Moderation and verification
│   ├── operation/          # Health/audit UI, owner controls, and lifecycle events
│   ├── booster/            # Booster custom roles/rooms and cleanup
│   ├── minigames/          # Economy/card, persistent multiplayer, and Vietnamese word games
│   ├── funny_things/       # Fun meters, cards, birthday, and tarot features
│   ├── interaction/        # Social and optional NSFW interactions
│   └── ...
├── data/                   # Word lists, filters, and game datasets
├── assets/                 # GIF constants, lunch media, and public-domain tarot scans
├── fonts/                  # Bundled quote-card fonts, licenses, and source notes
├── scripts/                # One-off data preparation/migration utilities
├── test/                   # Unit tests and development utilities
├── Dockerfile
└── docker-compose.yml
```

To add a cog, create a module containing an asynchronous `setup(bot)` function
and call `await bot.add_cog(...)`. Production discovers it automatically;
development uses its local cog profile. Prefix helper filenames with `_` when
they should not be loaded as extensions.
