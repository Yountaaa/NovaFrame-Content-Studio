# NovaFrame Content Studio

NovaFrame turns trusted science and nature sources into vertical videos with original motion graphics, Piper narration, burned-in captions, and a technical quality gate. It is designed for a public GitHub repository and a daily GitHub Actions run. The default is review mode: it creates videos and reports, but does not post them.

**Brand:** NovaFrame · *Big ideas, beautifully in motion.*  
**Visual identity:** deep navy, mint, and warm gold; the animated mark and dashboard are in `site/`.  
**Languages:** English enabled; French is prepared but requires the optional translation service.  
**Daily target:** 10 distinct videos total, at most 10 uploads to each platform.

> This is a tested software starter, not a promise of ten finished videos every day or viral reach. The daily source set can contain fewer than ten eligible topics. Real cloud rendering and account publishing still need to be tested in the owner's GitHub and social accounts.

## Start here

1. Read [the zero-cost and platform limits](#what-is-free-and-what-is-limited).
2. Follow [docs/INSTALLATION.md](docs/INSTALLATION.md) if you want to run a local review.
3. Follow [docs/CONNECTIONS.md](docs/CONNECTIONS.md) to prepare a public GitHub repository and connect accounts later.
4. Check [docs/TEST_REPORT.md](docs/TEST_REPORT.md) for the tests actually run for this delivery.

The local application defaults to review mode. A cloud run remains review-only until the GitHub repository variable `AUTO_PUBLISH` is explicitly changed to `true` and one or both platform variables are enabled. YouTube defaults to **private** uploads in `config.toml`.

## What it does

- Reads a small set of curated facts and discovers candidate stories from official NASA, ESA, NOAA, and U.S. National Park Service RSS feeds. It does not scrape social networks.
- Keeps the source link with each idea and rejects unapproved feed URLs or short summaries.
- Writes concise English narration from sourced facts. Cloudflare Workers AI can optionally reframe the hook; factual body text stays source-grounded. French translation is only enabled when Workers AI is configured and passes number-preservation checks.
- Produces moving, original 2D illustrations with Pillow and FFmpeg, not still-image slides. The rendering engine is intentionally described as motion graphics; it is not a true 3D renderer.
- Synthesizes narration with Piper. The selected English voice is `en_US-joe-medium` (CC0); the optional French voice is `fr_FR-mls-medium` (CC BY 4.0). There is no music track or borrowed creator footage.
- Burns phone-readable captions into a 9:16 MP4 and checks dimensions, codecs, frame rate, narration audio, duration, subtitle bounds, duplicate sentences, title/narration match, and full decode. A video that fails the bounded retries is quarantined and is not eligible for publishing.
- Keeps ideas, runs, video status, platform identifiers, official metrics, and errors in SQLite. Stable IDs and remote reference markers help prevent duplicates after a retry.
- Stores the source publication date, consultation date and link with each factual script; the dashboard shows this provenance, attempts and errors.
- Atomically reserves publication slots in SQLite to prevent two workers from starting the same post. Per-run and daily limits are configurable and capped at ten by the code.
- The global target, per-execution limit, and independent YouTube/Instagram daily and per-execution caps are in `config.toml`.
- Provides a responsive dashboard using recorded database values. Topic and visual-format averages are only shown after at least three measured published videos; they are descriptive signals, not a claim to predict popularity.
- Implements YouTube Data API and Instagram Login publishing through their official interfaces. Instagram's required video URL is served temporarily from GitHub Pages; after the upload attempt the daily workflow deploys the dashboard without the temporary video files.
- Includes a `publish --dry-run` mode that checks eligibility without contacting a platform or changing publication records.
- Declares the synthetic narration/visuals through YouTube's altered/synthetic-content field and Meta's `is_ai_generated` media flag.

## Architecture

```mermaid
flowchart LR
  A[Official RSS + curated facts] --> B[Select up to 10 distinct topics]
  B --> C[English script + source link]
  C --> D[Piper narration]
  C --> E[Pillow motion graphics]
  D --> F[FFmpeg vertical MP4 + captions]
  E --> F
  F --> G[FFprobe and content checks]
  G -->|pass| H[Review artifact · 7 days]
  G -->|fail| I[Bounded retry then quarantine]
  H --> J{Explicit AUTO_PUBLISH switch}
  J -->|YouTube enabled| K[YouTube Data API]
  J -->|Instagram + Pages enabled| L[Temporary GitHub Pages media URL]
  L --> M[Instagram Graph API]
  K --> N[SQLite history + official metrics]
  M --> N
  N --> O[Honest dashboard]
```

GitHub Actions runs on an ephemeral Linux runner. FFmpeg, Python, the voice model, and the video files exist only for the workflow; the computer owner's machine does not need to remain on. A small Actions cache carries the SQLite history and pending review videos between daily runs. Review videos and the report are workflow artifacts with a seven-day expiry. Pushes and pull requests run a separate test workflow, and Dependabot checks Python and Actions dependencies weekly. The public dashboard is deployed only after GitHub Pages has been enabled in repository settings.

## What is free and what is limited

| Service | Use | Cost and practical limit | Morocco/account notes |
|---|---|---|---|
| GitHub Actions | Daily Python, Piper, FFmpeg, and tests | Standard runners are free for public repositories. The workflow caps one job at 360 minutes. Scheduled starts use UTC and may be delayed. GitHub may restrict excessive or disproportionate use; this is not a guaranteed rendering service. | No Morocco-specific restriction found in the official service documentation reviewed. A GitHub account and a **public** repository are required for the planned zero-cost path. |
| GitHub cache | SQLite history and up to seven days of pending files | Cache has a 10 GB repository limit; unused caches can be evicted after a week. The code also relies on remote publication markers as a recovery aid. Cache is not an archival database. | Cache is part of Actions; no additional paid account. |
| GitHub Actions artifacts | Videos to inspect and the run report | Kept for 7 days in this workflow. Anyone with read access to a public repository can download its artifacts, so treat review videos as public. | No separate storage account. |
| GitHub Pages | Dashboard; short-lived public URLs for Instagram media | Free for a public repo. Published site maximum is 1 GB and the soft bandwidth limit is 100 GB/month. The temporary videos are public while Instagram fetches them, then the next Pages deployment contains only the dashboard. | Pages must be enabled once in repository settings. This is a public URL, not private storage. |
| Cloudflare Workers AI (optional) | Hook framing and later French translation | The Free plan has a daily 10,000 Neurons allowance; requests can stop at the free limit. It is not required for English fallback scripts and no paid plan is configured. | Cloudflare account and API token are optional; availability and account onboarding were not tested from the user's account. |
| YouTube Data API | Shorts upload and video statistics | The current upload quota bucket documents 100 uploads/day per API project; this project is capped at 10. YouTube can separately impose lower channel-level daily caps. The account's OAuth setup and channel cap have not been tested. | Requires OAuth, an eligible channel, and account authorization. |
| Instagram API with Instagram Login | Reels upload and available insights | Official publishing quota is up to 50 posts in a rolling 24 hours; NovaFrame caps 10/day. Reels require a publicly accessible `video_url`. | Requires a professional Instagram account and the requested API permissions. Instagram Login does not require a linked Facebook Page in the current API path. App/account eligibility remains untested. |
| Piper + Pillow + FFmpeg | Narration and video production | Open-source software; no per-video fee. Piper's engine is GPL-3.0. Model licenses differ: the selected English model is CC0, and the optional French model is CC BY 4.0. | Runs on the GitHub Ubuntu runner; cloud speed has not yet been measured. |
| Cloudflare Workers (not used to render) | Compared as a serverless alternative | Free Workers have a 10 ms CPU limit per request and 128 MB memory; suitable for small API work, not this FFmpeg/Piper video render. | No reason to create a Worker for the chosen render architecture. |

### Audio and visual tools considered

| Option | Strengths | Trade-offs for NovaFrame | Decision |
|---|---|---|---|
| Piper (`piper-tts`) | Local CPU synthesis, no per-request charge or hosted speech dependency; practical for a small daily batch. | The engine is GPL-3.0 and the voice model has its own license. The chosen Joe voice is CC0; the optional French MLS voice is CC BY 4.0. Keep attribution and license notices with any redistributed voice/model. | Selected for English. It has not yet been timed on GitHub Actions. |
| Coqui TTS maintained fork (`coqui-tts`) | Broader model choices and active maintenance; can be evaluated for more expressive narration. | PyTorch/model downloads increase setup size and render time. Each model has separate terms and resource requirements. It needs a measured voice quality and runtime comparison before replacing the smaller default. | Not selected for the first daily pipeline. |
| `edge-tts` | No API key and quick setup for a prototype. | It calls Microsoft's Edge online speech service through a community wrapper, sends narration text off-runner, and is not a documented, stable commercial API. This makes it a poor fit for reliable scheduled production. | Excluded from the production path. |
| Pillow + FFmpeg motion graphics | A small, deterministic Python renderer with familiar system tools; no external image/video generation bill or footage licensing dependency. | Procedural 2D visuals are less expressive than hand-authored scenes and are not true 3D. FFmpeg's license depends on how it is built; this project uses the runner's system package and does not bundle a binary. | Selected for the first version. |
| Manim Community Edition | Strong scripted vector animation for mathematical and explanatory scenes; MIT-licensed. | It adds a larger scene-rendering stack, and the current story format would need authored scene templates. The Actions runtime has not been benchmarked. | A candidate for a later explanatory-video renderer. |
| Blender | Full 3D modeling, lighting, camera, and animation. | True 3D is possible, but no timing or memory benchmark exists for ten daily renders on a standard hosted runner. GPU availability is not assumed. | Deferred until a small hosted-runner benchmark demonstrates headroom. |

The library choices are engineering trade-offs, not a claim that one voice sounds best. See [the test report](docs/TEST_REPORT.md) for what was and was not measured. References: [Coqui TTS FAQ and maintained fork](https://coqui-tts.readthedocs.io/en/latest/faq.html), [`coqui-tts` package](https://pypi.org/project/coqui-tts/), [`edge-tts` project and service limitation](https://github.com/rany2/edge-tts), [Manim Community documentation](https://docs.manim.community/en/stable/), [Blender manual](https://docs.blender.org/manual/en/latest/), [FFmpeg legal notes](https://www.ffmpeg.org/legal.html), [Piper commercial use](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/COMMERCIAL_USE.md).

Official references: [GitHub Actions billing](https://docs.github.com/en/actions/concepts/billing-and-usage), [workflow scheduling and syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax), [cache limits](https://github.com/actions/cache#cache-limits), [artifact access and expiry](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/download-workflow-artifacts), [Pages limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits), [Cloudflare Workers limits](https://developers.cloudflare.com/workers/platform/limits/), [Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/), [YouTube quota](https://developers.google.com/youtube/data/determine_quota_cost), [YouTube upload endpoint](https://developers.google.com/youtube/v3/docs/videos/insert), [Instagram publishing](https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/content-publishing), [Instagram app review](https://developers.facebook.com/docs/instagram-platform/app-review), [Piper licensing](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/LICENSING.md).

The rules and service quotas can change. These links were checked on 18 December 2026. GitHub's free public-runner policy remains subject to its terms, and GitHub Pages has soft limits. If the account or service refuses a free operation, the workflow fails closed; it does not switch to a paid plan.

## Known limits

- **Ten is a target and safety cap, not guaranteed supply.** The project has ten curated facts, a 45-day reuse cooldown, and four official RSS feeds. If those feeds do not provide enough new, sufficiently detailed topics, it creates fewer videos and records why.
- **Discovery is deliberately narrow.** The first version does not query general trend databases, scrape search pages, or estimate virality. Historical official views can softly reorder topics after at least three measured videos in a category. It does not yet optimize individual hooks or durations from retention experiments.
- **Graphics are procedural 2D motion graphics.** True 3D was excluded because the free hosted runner is not a reliable 3D render farm. This choice is visible in the product description and does not use a fake 3D claim.
- **French is not the default.** The code refuses to produce French when the free translation integration is missing or changes source numbers. Voice and attribution requirements are recorded in `config.toml`.
- **Ten full renders have not been measured on GitHub's runner.** A public runner has limited CPU and a six-hour job ceiling. The workflow might produce fewer videos or time out; it never converts a timeout into a paid service.
- **No real account publishing has been tested.** YouTube OAuth, Instagram permissions, channel upload limits, and Page deployment need the owner's account and one-time settings.
- **The GitHub repository has not been created or pushed.** No authenticated GitHub CLI/session was available in this workspace. The exact setup steps are in [docs/CONNECTIONS.md](docs/CONNECTIONS.md).
- **A sample review run can never publish.** Manual production has separate `sample` and `publish` controls; publishing sample content is blocked even if the repository's scheduled auto-publish switches are enabled.
- **Failed renders can recover.** A quarantined or interrupted render can retry on a later run with the same stable video identifier. A completed video remains idempotent and is not regenerated as a duplicate.

## Project layout

```text
.github/workflows/daily.yml   Daily scheduled production, review artifact, optional publishing
.github/workflows/ci.yml      Tests and syntax checks on pushes and pull requests
.github/dependabot.yml        Weekly dependency update proposals
config.toml                   Brand, limits, voices, schedule, platform switches
data/seed_ideas.json          Ten curated facts with primary-source links
src/novaframe/                Modular pipeline, renderer, quality checks, API adapters, CLI
site/                         Static dashboard and public Pages build output
tests/                        Offline unit and integration-style tests
docs/                         Beginner setup, connection, operations, and test report
```

Never commit `.env`, `.secrets/`, `client_secrets.json`, `token.json`, private keys, or a real OAuth token. `.gitignore` excludes them. Before making the repository public, use GitHub's secret scanning and inspect the staged file list.

## Useful commands

```text
novaframe run --count 10 --sample --language en
novaframe dashboard
novaframe doctor
novaframe publish --platform youtube --dry-run
novaframe stats
novaframe auth-youtube
novaframe auth-instagram
novaframe refresh-instagram
```

`run --sample` uses the ten curated facts and still generates real voice/video if FFmpeg and Piper are installed. Local publication is locked until you deliberately set `PUBLISH_ENABLED=true` and the platform is separately enabled. See the guides before connecting an account.

## Date and age notes

YouTube and Google account age rules vary by country; Google's published table sets 13 for countries not specially listed, including Morocco. Meta's Instagram terms generally require users to be at least 13, subject to local law and account-specific rules. The account owner must meet the current local requirements. See [Google age requirements](https://support.google.com/accounts/answer/1350409) and [Instagram Terms](https://help.instagram.com/581066165581870).

