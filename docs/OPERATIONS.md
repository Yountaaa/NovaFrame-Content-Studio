# Daily operation and troubleshooting

## Daily run

The daily workflow runs at 07:25 UTC. GitHub's schedule can start late or be skipped during service load; this is a once-a-day batch, not an always-on server. Each run:

1. Restores the cached SQLite history and recent pending video files.
2. Installs FFmpeg and the Python project, then runs offline automated tests.
3. Selects up to ten fresh source-backed English ideas, makes narration and motion graphics, and runs the technical checks.
4. Quarantines videos that fail all three total attempts.
5. Keeps publishing locked unless `AUTO_PUBLISH=true` and the relevant platform is enabled.
6. Stores output videos and a report as a seven-day Actions artifact, updates SQLite, and refreshes the dashboard.

If a generation attempt is interrupted or quarantined, the next run can retry the same stable video key. Completed outputs and successful platform posts are skipped on retry. GitHub cache is best-effort state storage, so it is not a guaranteed backup or durable database.

If a platform call fails, the video remains eligible for a later retry as long as its review artifact is still within the seven-day retention window. If the SQLite cache is evicted or expired, the workflow may lose local retry history; YouTube and Instagram remote markers help recover recent posts, but they are not a permanent archive. Check the Actions run summary and `reports/latest.json` before changing any setting.

## Safe review

- Use the `sample` option only for a review run. It uses the ten curated source-linked facts.
- Download the `novaframe-review-…` artifact from the run page and play every MP4.
- Read the attached JSON report; `ready` means the technical checks passed, not that a human fact-check or editorial review is complete.
- Keep `AUTO_PUBLISH=false` while reviewing.
- A public repository exposes artifacts to anyone who can read it. Avoid private or unreleased content.

## Troubleshooting

| Symptom | What to check |
|---|---|
| Fewer than ten videos | The current RSS feeds may not contain enough fresh summaries; previously used ideas have a 45-day cooldown. This is recorded in the run report. The system does not reuse recent facts just to fill the target. |
| `ffmpeg` or `ffprobe` missing | The cloud workflow installs FFmpeg. Locally, install FFmpeg and ensure both commands are on PATH. |
| Piper cannot download a voice | Check the runner's access to the voice model repository and rerun. A failed voice/render goes to quarantine after the configured retries. |
| Video appears under `quarantine` | Open the report for the sanitized error. Quarantined media cannot be published. Correct the source, rendering environment, or caption issue before retrying. |
| YouTube says quota exceeded or daily limit | YouTube's channel upload cap can be lower than the API project quota. Wait for the channel's limit to reset; do not create another account or project to evade a platform cap. |
| OAuth token expired | Reconnect YouTube with `novaframe auth-youtube`. Refresh the long-lived Instagram token locally with `novaframe refresh-instagram`, then replace its GitHub secret. |
| Instagram says video URL unavailable | Check that Pages is enabled, `PAGES_ENABLED=true`, and the app has access to the Instagram professional account. The API fetches the public file during the run; a failed run can be retried while the source artifact is still retained. |
| Instagram limit reached | Wait for the rolling limit to reset. NovaFrame checks the official endpoint before publishing; do not attempt to bypass the limit. |
| Dashboard has no counts | It displays real SQLite data. Open the latest workflow, make sure it completed far enough to save its cache, then refresh the dashboard after the next Pages deployment. |
| Cloud render exceeds six hours | GitHub's public hosted runner has a six-hour job maximum. The workflow records the failure; there is no paid fallback. Reduce the daily volume or use a separate genuinely free host only after checking its current terms. |

## Security and retention

- Tokens belong in GitHub repository **Secrets**. Account IDs, switches, and non-secret model selection belong in **Variables**.
- The `.secrets/` directory, `.env`, downloaded voice models, SQLite database, temporary work files, and MP4 outputs are excluded from source control.
- GitHub cache stores only SQLite state and recent review MP4s. The database has no credential columns.
- GitHub Actions review artifacts last seven days. The project removes old MP4 output after the same period. GitHub cache is limited to 10 GB and is subject to eviction.
- Instagram media is briefly hosted on public GitHub Pages and removed by the final deployment. Public exposure is necessary for Meta's official `video_url` fetch.
- If you change the public repository to private, the zero-cost runner assumption may no longer apply. Recheck Actions billing before continuing.

