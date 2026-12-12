# ai-daily

Publishes **https://timodonnell.info/ai-daily** ("The-Good-Guy-AI-Daily"): the last 48 hours of news that matters if you
run AI on your own affordable hardware. That means open-weight models that top their class, engines and tricks that speed up
old hardware, cheap/unlockable/memory-modded cards before prices climb, image/video/audio models, security problems in
the open-model world, companies using open models for real work, and the moment several sources start talking about
the same new thing. Stock prices, funding rounds and earnings are scored down.

- `ai-daily`: fetch, score, summarize, build, then commit and push `ai-daily.html` to `~/tim-odonnell.github.io`
- `ai-daily --no-push`: build and save locally (`~/AI-Daily-Reports/latest.html` + `<date>.html`), no publishing
- `ai-daily --out FILE [--no-llm]`: preview only. It reads the saved history and changes nothing.
- Timer `ai-daily.timer`: every day 02:20, inside the 01:00-03:10 night window. Persistent. A failure shows a pop-up.
- Install: `./install.sh`

## How it works (standard-library Python, `bin/ai-daily`)

1. **Collect.** Every request uses the honest client name `ai-daily/1.0`, one request per feed per night. Sources:
   - Hacker News (Algolia search, 20 queries, stories with 8+ points)
   - Hugging Face trending models. A model new to the top 40 is flagged; re-uploads of one model are grouped.
   - Hugging Face, Simon Willison and Qwen blogs
   - TechPowerUp, Phoronix and ServeTheHome
   - ServeTheHome "Great Deals" and Level1Techs forums, Lobsters
   - MarkTechPost
   - GitHub release/commit feeds for llama.cpp (only model/speed/backend builds, no CI noise), ik_llama.cpp, ComfyUI,
     llama-swap and Ollama
   - Seven Google News searches
2. **Score.** Fixed keyword rules per section (`CATS`): hardware, engines, new open models, image/video/audio,
   security, policy & licenses, open models at work. Some stories are dropped completely:
   - closed-model news (GPT/Claude/Gemini...) that doesn't involve open models
   - help threads (unless 50+ points)
   - stories that fit no section
   - model/media stories whose weights look API-only

   Security and policy stories must mention the open-model stack; "at work" stories need company + adoption verb + open
   model in the headline. Primary sources get +1, rewrite/aggregator sites -2.5, markets/funding/ads are penalised.
3. **Group by name.** The same distinctive name (Ideogram 4.6, Qwen4-35B-A3B...) in the same section becomes one story.
   A Hugging Face page also absorbs the news headlines that announce that model, and all open-weight bills/bans of the
   night become one policy story. "N sources" counts distinct outlets; up to 3 other headlines are listed under "Also".
4. **Facts (script, never the model).**
   - From the Hugging Face API: parameters / active parameters, license, context, and "GGUF ready" if
     unsloth/bartowski/ggml-org/... or the maker has a GGUF
   - Size guide: LLM Q4 ≈ 4.5 bits/weight with a fits-16-GB note; MoE notes active size; media models give 16-bit size
   - GB / t/s / $ / "Nx faster" figures printed in the story
   - "already on your box" (llama-swap config + ~/ubu/models). That pushes a model's own release page down and an
     engine or hardware story about it up.
5. **Engine changelog.** One block with only new model support, new quants, speed work and new options from llama.cpp,
   ik_llama.cpp, Ollama, ComfyUI and llama-swap. Fixes, CI, renames and release candidates are left out.
6. **Summarize.** The local E2B writes one concrete sentence per shown story (size, memory, speed, price, license,
   hardware), using only the story's own text. A sentence is dropped if it has a number that isn't in the source, or if
   it only repeats the headline. Filler like "which matters for local AI" is cut. At night it uses the Good-Guy-Economy
   E2B already loaded on :8099. By day it uses llama-swap's `gemma-4-e2b-unsloth`, but only if llama-swap is idle (it
   unloads it afterward). It waits for an economy re-run to finish first.
7. **Quality over quantity.** Top stories need score 8+ (at most 2 Hugging Face pages). Sections need 5.5+, at most 6 each,
   and are never padded. A Hugging Face model is "new" when first seen in the top 40 today and made in the last 10 days.
8. **Rising today** (names vs the 7-day average) and the **price watch** (`watchlist.json`: rows only for cards in the news
   or with a price on record; the rest listed as "quiet" with eBay-sold links).
   **Off the map** is the net for the unexpected: names first seen this week in *any* fetched headline (including
   stories the keyword rules dropped), mentioned by 2+ independent (non-aggregator) sources, not already covered by the
   page or already on this laptop, and touching AI somewhere. Max 4; a name shown before returns as "back, day N" for
   up to 14 days. History in `data/offmap.json` (first run seeds it from older headlines in the fetch).

Tuning: `ai-daily --cached --out /tmp/x.html [--no-llm]` rebuilds from the last fetch (`data/fetch-latest.json`) without
touching the sources or the saved history.

## Hardware-mod radar (`bin/hwradar.py`)

Goal: flag a hardware mod that helps local-AI homelabs (memory/compute unlocks, VRAM mods, firmware/fuse tricks, P2P/PCIe
unlocks) within ~24 h of its first public mention, before the press and before used prices move. Built from the CMP 170HX
case: the first signs (2026-07-18) were a GitHub commit "Memory working!", copies of the repo and two Hacker News posts
with 2-3 points. The first news article came on 2026-08-10, by which time prices had already moved.

- **Signals:**
  - GitHub repo search (created or pushed in 48 h)
  - GitHub commit search (success phrases)
  - Hacker News stories **and comments, no points floor**
  - Google News in English and Chinese (解锁 显存 / 矿卡 / 魔改)

  It uses the gh login when the keyring is unlocked, otherwise GitHub's no-login limits, paced, with retry.
- **Rules (script):** a hardware name (per card model: CMP 170HX and CMP 40HX are different stories) plus a mod word or a
  capacity jump (8 GB → 64 GB, MiB pairs, "unlock … 64GB"). Game, phone and music "unlocks" are filtered out. When sizes
  disagree, the smaller firm claim wins over a "may be" one.
- **Claim ladder:** research → claimed working → independently confirmed (3+ independent accounts, 10+ forks or 3+ same-name
  copies) → in the press. Shown in a framed box at the top of the page.
- **Tracking:** each card is followed for 14 days (`data/radar.json`). The first time a card reaches "claimed working" it
  gets a critical desktop pop-up.
- **Replay test:** `ai-daily --replay-radar 2026-07-19T06:20 [--out box.html]`. Every query is bounded to that moment;
  forks and copies are counted up to then, and the README is read at the last commit before then. Nothing is saved.
  Results:
  - 2026-07-18 06:20: CMP 170HX "research" (the 80GB probe commits, 6 copies)
  - **2026-07-19 06:20: CMP 170HX "independently confirmed, → 64 GB"** (Memory working! commit, both HN posts, 8 copies,
    11 accounts), about 8.5 h after the commit and 3 weeks before the press
  - 2026-06-20: nothing (no false alarm)
  - 2026-10-01: also a fresh CMP 70HX unlock attempt
- **HBM memory-unlock watch (the user's top priority, 2026-12-11):** `HBM_CARDS` lists every HBM GPU with its stock sizes:
  V100/GV100/Titan V/CMP 100-210, P100, A100/A800/A30, CMP 170HX, H100, MI50/MI60/Radeon VII, MI100/MI210, MI25/Vega, Fury/Nano.
  `hbm_check()` fires on the card plus an explicit "N GB → M GB" (ratio ≥ 1.25), or unlock/mod/flash words next to memory
  words (English and Chinese). Sale posts, benchmarks and plain "V100 32GB" mentions are ignored, because 32 GB V100s exist
  from the factory. "claims… anyone tried?" counts as chatter, "works / confirmed / 成功" as firm.
  - Dedicated GitHub, HN and English/Chinese news searches.
  - Also scans every forum, blog and news item ai-daily fetched that night (Level1Techs, ServeTheHome, Phoronix…).
  - An HBM item is **alerted at its first sighting, even as chatter**: a critical pop-up, pinned at the top of the radar
    with an "HBM memory unlock · stock N GB" chip. One alert per card (`hbm_alerted` in radar.json).
  - Unit cases: 8 positives (V100 16→32, Chinese 解锁, MI50, Titan V 12→16, Radeon VII, P100, CMP 170HX, rumor) and
    7 negatives (sale, benchmark, phone unlock, review…) all pass.
- **Where mods surface first (survey 2026-12-12) and what the radar reads for it:**
  - CMP 170HX: GitHub → Discord → HN (2-3 pts) → Chinese community → news (3 weeks) → Level1Techs (4 weeks)
  - 2080 Ti 22 GB, 3070 16 GB, 4090 48 GB: a modder's YouTube video (VIK-on) and the Chinese market (AutoDL cloud, Xianyu,
    X posts); the English press came months later
  - V100 SXM2→PCIe adapters: Chinese hobbyist boards sold on Xianyu

  So, besides GitHub, HN and news, the radar reads (`FORUM_FEEDS`, live runs only):
  - all ServeTheHome forums, Overclock.net, EEVblog
  - V2EX (硬件 + tech, Chinese), Lemmy LocalLLaMA
  - YouTube feeds: Level1Techs, ServeTheHome, Digital Spaceport, Alex Ziskind, Hardware Haven, Jeff Geerling
  - **4chan /lmg/** (public JSON API, 1 request/s). Only posts passing the mod/HBM rules count, and only the matching
    phrase is shown, never whole posts.
  - **TechPowerUp VGA BIOS database**: a newly uploaded BIOS with a memory size never seen before for that card, and
    larger than all of them ("first RTX 3080 24 GB BIOS — otherwise 8/10/16 GB"), means someone dumped a modded card.
    The first run only records a baseline (`data/tpu-bios-seen.json`).

  Refused or not readable, and not worked around: Chiphell (567), Bilibili (412), Gitee, Xianyu, Discord, X, Reddit.
- **Can't see:** Discord (closed), Reddit (API closed to new apps since 2026-10-31, RSS ended 2026-11-13), X.

## Sources that refuse scripts (not worked around on purpose)

- **eBay**: robots.txt bars bots from search pages (`Disallow: /*_kw`) and scripts get 403. eBay's sold-price API is not open
  to the public.
- **bestvaluegpu.com**: Vercel browser check.
- **Reddit** (r/LocalLLaMA etc.): 429/404 for scripts. Checked 2026-12-12 (secondary sources; Reddit's own pages block scripts):
  new Data API access requests closed 2026-10-31, RSS ended 2026-11-13, the remaining public API is due to end by March 2027,
  and Reddit's Developer Platform (Devvit) runs on Reddit's servers, not on a home machine. So no Reddit source for now.

## State (in `~/AI-Daily-Reports/data`)

- `seen.json`: stories already shown (10 days; repeated only with 300+ HN points)
- `fetch-latest.json`: the last raw fetch (for `--cached` tuning runs)
- `hf-trending.json`: Hugging Face top 40 + the date each model was first seen there
- `terms-history.json`, `price-mentions.jsonl`, `stories-<date>.json`: what each day's page showed

Run log: `~/AI-Daily-Reports/run.log`.

## License

**The Median Line License (draft)**. See [LICENSE](LICENSE).

## GitHub login for the nightly push

Same as daily-pages: the site checkout pushes over SSH port 443 with the deploy key `~/.ssh/daily-pages-deploy` (write access
to the website repo only). Both publishers take `~/.cache/site-publish.lock` around their git steps.
