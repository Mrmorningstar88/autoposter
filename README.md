# Gabriel Santos · Telegram autoposter

Posts to @sanstostrades in Portuguese, Monday–Friday, Brazil time (BRT):

| Time  | Post |
|-------|------|
| 09:00 | Good-morning card with the main markets (gold, FX, dollar/real, bitcoin, oil, silver, S&P 500, Ibovespa) |
| 11:00 | Overview of one asset (4H chart, trend, support/resistance) + 3 related markets. The asset is yesterday's poll winner; with no votes it is the biggest mover |
| 13:00 | Trading signal from the source channel (only if it was posted in the last 90 min, during Brazilian daytime). If none: the result of an earlier signal (a limit entry not reached within 24 hours is cancelled, with no result). If none: our own chart setup. Every signal and result ends with the DM hook |
| 15:00 | Native Telegram poll "which asset should I analyse tomorrow?". It closes at the next 11:00 run; the result is sent to you and decides the 11:00 asset |
| 17:00 | Manual |
| 19:00 | Same as 13:00. On Friday the market has closed by then, so no new entry: a result or a panorama |
| 21:00 | News carousel (album): cover with the day's 5 stories, one slide per story with the market's reaction, market-close card; roundup text as caption |

Saturday and Sunday (BRT):

| Time  | Post |
|-------|------|
| 09:00 | Manual: good morning, motivational sport post with images |
| 11:00 | US and world economy carousel: up to 5 stories from the last two days (Fed, Wall Street, China, Europe, oil…), one slide each; stories already used in a carousel are skipped |
| 13:00 | Manual: motivational video |
| 15:00 | Manual: luxury car post |
| 17:00 | Manual: luxury life post |
| 19:00 | Manual: luxury dinner, family vibes post |

See **RULES.md** for the owner's rule book (no repeats, no personal info, never stop, keep the schedule).

## Relay channel (VIP)

`channels.json` entry with `"mode": "relay"` (same bot). It gets no daily slots: every
new post of the signal source (the source channel) is relayed right away, any market (gold, FX majors and crosses incl. JPY, silver,
oil, indices, BTC/ETH):

- a signal → our Portuguese chart card with entry, SL, TP1, TP2 (text card if the market has no chart data);
- a trade update (TP hit, SL to entry, close…) → translated to Portuguese by AI, only when `ANTHROPIC_API_KEY` is set;
- no signature (`"brand": ""`), no DM line, no footer. Levels more than 6% from the market are never relayed (misread post).

The workflow runs at :07/:27/:47 every hour while forex trades; a run with no slot due checks the bot's unread updates
(`slots.py relay`, standard library, seconds) and stops if nothing new arrived. Source posts older than 2 hours are not relayed.
Run it by hand: Actions → Post charts to Telegram → mode `relay`.

## VIP posts (`"vip": true`, Gênio do Forex | VIP)

On top of the relayed signals (`vip.py`, run on every relay pass), Brazil time, Monday–Friday:

| When | Post |
|------|------|
| as it happens | result of every relayed signal: TP1 (half closed, stop to entry), then TP2, zero or stop, with the money line |
| 08:30 | Plano do dia: gold 4H by Arut's method (wick levels, zones, channel, log-Fibonacci, time cycle, two scenarios with invalidation) + today's high-impact news (ForexFactory feed) |
| 12:00 Tue, Thu | short lesson (risk, lot size, how to open a signal at FxPro…), rotating |
| 18:00 | Resultado do dia: every signal closed since the last summary, total in $ and % |
| 19:30 Fri | Resultado da semana |

Money: every signal followed with 1% risk ($10 on a $1,000 account), half closed at TP1 with the stop moved to the entry,
half at TP2 or at zero. A limit entry not filled within a day counts as nothing. Results come from market candles, no AI.
Signals relayed before the VIP posts started get no result post. Remove `"vip": true` to stop these posts.

## Public repo

The repo is public (free Actions minutes). Private values live in secrets and `channels.json` refers to them as `"$NAME"`:
`OWNER_USERNAME` (optional). Logs never print source texts, chat titles or ids; dry runs hide captions
unless `SHOW_CAPTIONS=1`.

## Setup

1. **Bot token**: repo **Settings → Secrets and variables → Actions → `TG_BOT_TOKEN`**. The bot must be an admin of @sanstostrades.
2. **Signal source**: add the same bot as an admin of the source channel. `signal_source` in `channels.json` is matched against the source channel's title or id.
3. **DM line**: the public handle for DM requests goes in `channels.json` → `"dm"` (empty = no DM line). Never a personal account.
4. **Poll reports and alerts by Telegram**: open the bot in Telegram and press **Start** (as the `dm` handle). The next run learns your chat id automatically. Reports are also posted as comments on the "📊 Relatório de enquetes" issue.
5. **AI copywriting** (optional): add the secret `ANTHROPIC_API_KEY`. Without it every post uses the built-in Portuguese templates.
6. **Emoji**: every asset line starts with its icon (🥇 Ouro, 🥈 Prata, 🇪🇺 EUR/USD, 🇬🇧 GBP/USD, 🇯🇵 USD/JPY, 💵 Dólar, 💰 Bitcoin, 🛢 Petróleo, 🇺🇸 S&P 500, 🇧🇷 Ibovespa), with 📈/📉 for direction, a bold title and bold labels. `emoji.json` maps these emoji to animated (custom) ones from Telegram packs. Telegram shows animated emoji in a channel only when the bot has a collectible username bought on Fragment and assigned to it. Until then readers see the ordinary emoji in the same places, and the daily report says which one is showing. Run the workflow in `emoji` mode to list packs (numbered sheets in the run's `charts` artifact) when you want to change an emoji.

## Gold prices

Charts use gold futures (GC=F) and the posts show spot gold, so every run measures the gap between the two (about $21 in
October 2026), from the spot prices (gold-api.com) saved by earlier runs, each set against the futures minute bar of the
same moment. With fewer than 3 such samples, the last value measured in the previous 4 days is used, then $21. The run
log shows which. Each gold signal
keeps the gap it was posted with, so its result and the repeat check judge it on the same prices. To force a value, set
the `GOLD_BASIS` environment variable.

## When something breaks

A failed run opens (or comments on) a GitHub issue labelled `autoposter-alert`, which GitHub emails to you, and sends a Telegram DM if `OWNER_CHAT_ID` is set. Scheduled runs also re-enable the workflow so GitHub never pauses it for inactivity.

## Test and control

- **Actions → Post charts to Telegram → Run workflow**: pick `slot` and an hour to post that slot now. Tick *dry run* to only build the images (they are attached to the run as `charts`).
- Pause everything: **⋯ → Disable workflow**.
- GitHub drops and delays scheduled runs, so each slot has three attempts (:07, :27, :47 past the hour; GitHub is busiest at :00). The first one that runs posts the slot; the others see it is done and stop after a few seconds. A slot missed entirely is caught up within 90 minutes.
- Locally: `python daily.py run 9` (dry run) or `python daily.py run 9 --live`.
