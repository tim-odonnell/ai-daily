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
2. **Score.** Fixed keyword rules per section (`CATS`), plus a boost for local/affordable words and a penalty for
   markets/funding/ads (`PENALTY`). The same story from several sources is grouped and ranked higher ("N sources").
3. **Summarize.** The local E2B writes one sentence per shown story from that story's own text (feed text, the article's
   first paragraphs, or the model card). A sentence with a number that isn't in the source is dropped. At night it uses the
   Good-Guy-Economy E2B already loaded on :8099. By day it uses llama-swap's `gemma-4-e2b-unsloth`, but only if llama-swap
   is idle (it unloads it afterward) and never by unloading your model. If an economy re-run is in progress it waits for it.
   It stops asking the model after `--llm-minutes` (default 20).
4. **Rising today.** Model and tech names counted in headlines and compared with the last 7 days
   (`data/terms-history.json`).
5. **Price watch.** `watchlist.json` (edit freely): each card's news mentions today, plus the last dollar figure printed next
   to its name in any story (`data/price-mentions.jsonl`). It also adds an "eBay sold" link for a human to click.

## Sources that refuse scripts (not worked around on purpose)

- **eBay**: robots.txt bars bots from search pages (`Disallow: /*_kw`) and scripts get 403. eBay's sold-price API is not open
  to the public.
- **bestvaluegpu.com**: Vercel browser check.
- **Reddit** (r/LocalLLaMA etc.): 429/404 for scripts. Adding it would need a free Reddit API app login (OAuth "script" app).

## State (in `~/AI-Daily-Reports/data`)

- `seen.json`: stories already shown (10 days; repeated only with 300+ HN points)
- `hf-trending.json`: Hugging Face top-40 history
- `terms-history.json`, `price-mentions.jsonl`, `stories-<date>.json`: what each day's page showed

Run log: `~/AI-Daily-Reports/run.log`.

## License

**The Median Line License (draft)**. See [LICENSE](LICENSE).

## GitHub login for the nightly push

Same as daily-pages: the site checkout pushes over SSH port 443 with the deploy key `~/.ssh/daily-pages-deploy` (write access
to the website repo only). Both publishers take `~/.cache/site-publish.lock` around their git steps.
