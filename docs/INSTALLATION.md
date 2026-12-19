# Installation and first review

You can run this locally for a review, or upload the project to GitHub and let GitHub's Linux runner do the daily work. Local installation is not a permanent server.

## First cloud review (recommended)

1. Create a **public** GitHub repository and add the files in this project. Instructions are in [CONNECTIONS.md](CONNECTIONS.md). Do not upload `.env`, `.secrets/`, or any token file.
2. In the repository, open **Settings → Pages** and select **GitHub Actions** as the build and deployment source. This is needed for the live dashboard and for Instagram's temporary media URL, but not for YouTube or review artifacts.
3. Open **Actions → NovaFrame daily production → Run workflow**. Leave **Use the ten curated sample facts for review** checked. This run creates real video files; it can take a while on the free runner.
4. Open the completed run and download **novaframe-review-…** under Artifacts. The videos are MP4 and the same archive includes the report and dashboard files.
5. Review the clips before considering publication. The workflow does not publish while `AUTO_PUBLISH` is unset or `false`.

The scheduled job runs at 07:25 UTC. GitHub may delay scheduled runs. A new public repository may need its first run started manually to activate the schedule.

## Optional local review

Install Python 3.11 or later, FFmpeg (including FFprobe), then open PowerShell in the project folder and run:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
python -m unittest discover -s tests -v
novaframe run --count 10 --sample --language en
```

On first video, Piper downloads the configured English model. The output MP4s appear in `output/`; review them in any video player. `reports/latest.json` and `site/data.json` record the real run. For a locally served dashboard, use `python -m http.server 8000 --directory site` and open `http://localhost:8000` in a browser.

Windows PowerShell may block environment activation by policy. You can instead call `.venv\Scripts\python.exe -m pip ...` and `.venv\Scripts\novaframe.exe ...` directly, or use the cloud workflow. You do not need to change system execution policy.

The local test command does not require the social-media accounts. Real account tests are separate, require sign-in, and must only be run after the user has reviewed the videos.

Run `novaframe doctor` at any time to check Python, Pillow, Piper, FFmpeg, FFprobe, approved sources, YouTube token format/scopes, and Instagram account-ID configuration. It reports credential state as yes/no and never prints credential contents. It cannot validate a token's live permissions without contacting the platform. In a fresh checkout, missing FFmpeg or Piper means real video generation is not ready yet.

Before a live connection, use `novaframe publish --platform youtube --dry-run` or the Instagram equivalent. The output is marked `simulation_only`: it does not make an API request, upload a video, or change the saved publication state. A live post still requires both the global auto-publish switch and the platform switch.

