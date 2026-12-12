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

Tuning: `ai-daily --cached --out /tmp/x.html [--no-llm]` rebuilds from the last fetch (`data/fetch-latest.json`) without
touching the sources or the saved history.

## Sources that refuse scripts (not worked around on purpose)

- **eBay**: robots.txt bars bots from search pages (`Disallow: /*_kw`) and scripts get 403. eBay's sold-price API is not open
  to the public.
- **bestvaluegpu.com**: Vercel browser check.
- **Reddit** (r/LocalLLaMA etc.): 429/404 for scripts. Adding it would need a free Reddit API app login (OAuth "script" app).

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
