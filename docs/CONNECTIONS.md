# GitHub and account connections

No password, recovery code, client secret, or access token should ever be sent in chat. Enter credentials only on the official provider screen or the marked GitHub secret field.

## 1. Create the public GitHub project

1. Sign in to GitHub and choose **New repository**.
2. Name it `novaframe-content-studio`, select **Public**, and leave “Add a README” unchecked (the project already has one).
3. Upload the project files. Exclude `.env`, `.secrets/`, `client_secrets.json`, `token.json`, and any private key. The included `.gitignore` excludes these for a normal Git upload.
4. Open **Settings → Actions → General** and confirm Actions are allowed. In **Settings → Pages**, set the deployment source to **GitHub Actions**.
5. Open **Settings → Secrets and variables → Actions → Variables** and create these initial repository variables:

   | Name | Initial value |
   |---|---|
   | `AUTO_PUBLISH` | `false` |
   | `YOUTUBE_ENABLED` | `false` |
   | `INSTAGRAM_ENABLED` | `false` |
   | `PAGES_ENABLED` | `true` if you want the live dashboard; otherwise `false` |

6. Go to **Actions → NovaFrame daily production → Run workflow**, leave the sample option selected, and start one review run. Review the videos in the run's artifact before turning on either platform.

The sample option is always review-only, even if scheduled publishing is enabled. For a manually triggered non-sample production run, the separate `publish` input must also be selected before either platform can publish. Scheduled runs use the repository's three publishing switches.

Because the repository is public, all code, the Pages dashboard, and review artifacts can be viewed by anyone. Never put private drafts, personal data, OAuth files, or secrets in it.

## 2. YouTube Shorts

The connector uses Google's official OAuth flow and YouTube Data API. A channel's daily upload cap is separate from the API project's quota; check the channel's own current limit before relying on ten uploads. The initial configuration uploads as **private**.

NovaFrame sets YouTube's `containsSyntheticMedia` field because it uses a synthetic narration voice and generated motion graphics. Instagram Reels creation sets Meta's `is_ai_generated` flag. These disclosures identify AI use; they do not guarantee platform approval or recommendation eligibility.

1. In Google Cloud Console, create or select a project and enable **YouTube Data API v3**.
2. Set up the OAuth consent screen and create an OAuth client of type **Desktop app**. Download its JSON file as `.secrets/youtube-client.json` in a local copy of the project. Keep the file on your computer.
3. Install the project locally and run `novaframe auth-youtube`. A browser opens; sign in to the channel owner account and approve the requested YouTube upload/read permissions. The app saves a refreshable token to `.secrets/youtube-token.json`; it does not print the token.
4. In the public GitHub repository, open **Settings → Secrets and variables → Actions → Secrets → New repository secret**. Set the name to `YOUTUBE_TOKEN_JSON` and paste the *contents of the local token file* into the value field. This is a GitHub secret field, never a chat message or repository file.
5. To test upload behavior safely, set the repository variable `YOUTUBE_ENABLED=true` but keep `AUTO_PUBLISH=false`. A publishing run will remain locked. When ready, set `AUTO_PUBLISH=true`; uploads will be private until `config.toml` is deliberately changed.
6. To make uploads public only after review, change `privacy_status` in `config.toml` from `private` to `public` using GitHub's file editor. Commit the change only when you are ready.

Google's OAuth testing mode can issue refresh tokens that expire quickly. Configure the OAuth consent screen according to Google's current Personal-use guidance for a single owner account, or expect to reconnect if Google expires the token. The account owner's sign-in and consent are required.

Official help: [YouTube API upload guide](https://developers.google.com/youtube/v3/guides/uploading_a_video), [YouTube synthetic-media field](https://developers.google.com/youtube/data/reference/rest/v3/videos), [quota costs](https://developers.google.com/youtube/data/determine_quota_cost), [OAuth modes](https://support.google.com/cloud/answer/15549945?hl=en), [account age rules](https://support.google.com/accounts/answer/1350409).

## 3. Instagram Reels

This path uses **Instagram Login** at `graph.instagram.com`. It needs a professional Instagram account, permission to publish, and a public video URL. In this setup the public URL is provided by GitHub Pages for the short time Meta fetches the file. The daily workflow then redeploys the site without the video files. Anyone can fetch a temporary file while it is live.

1. Convert the Instagram account to **Creator** or **Business** if it is not already professional.
2. Create a Meta developer app and add the **Instagram API with Instagram Login** product. Request the current permissions `instagram_business_basic` and `instagram_business_content_publish`.
3. In local `.env`, set `INSTAGRAM_APP_ID` to the app ID. Run `novaframe auth-instagram`. In the masked prompts, enter the app secret and the temporary Instagram user token produced by Meta's official Login flow. The command exchanges it for a long-lived token and saves it under `.secrets/instagram-token.json`. Never commit or share this file.
4. In GitHub **Settings → Secrets and variables → Actions**, create the secret `INSTAGRAM_ACCESS_TOKEN` from that local file. Add the non-secret `INSTAGRAM_USER_ID` as a repository variable. Confirm `PAGES_ENABLED=true` and that Pages is set to use **GitHub Actions**.
5. Initially leave `INSTAGRAM_ENABLED=false` and `AUTO_PUBLISH=false`. After video review and permission setup, set both to `true`. NovaFrame publishes no more than 10 Reels in a rolling day and checks Meta's current publishing limit before uploading.
6. Long-lived Instagram tokens expire. Use `novaframe refresh-instagram` locally before expiry, then replace the GitHub secret with the new value. Do not put the refreshed token into the public repository.

The official API documents a limit of 50 posts in a rolling 24-hour period and says media must be available on a public server during the publishing attempt. App Review is not required for Standard Access when the app serves only accounts that the app owner owns or manages; broader use needs Advanced Access. Instagram Login's current publishing flow does not require a linked Facebook Page. Approval and account eligibility must still be completed in Meta.

Official help: [Instagram content publishing](https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/content-publishing), [Instagram media fields, including AI disclosure](https://developers.facebook.com/docs/graph-api/reference/shadow-ig-user/media/), [Meta's AI-label policy](https://about.fb.com/news/2024/04/metas-approach-to-labeling-ai-generated-content-and-manipulated-media/), [Instagram App Review](https://developers.facebook.com/docs/instagram-platform/app-review), [Instagram Login changes](https://developers.facebook.com/docs/instagram-platform/instagram-api/changelog/), [Instagram Terms](https://help.instagram.com/581066165581870).

## 4. Optional Cloudflare Workers AI

English template writing works without Cloudflare. To enable AI hook framing or French translation, create a free Workers AI account and place `CF_ACCOUNT_ID` as a repository variable and `CF_API_TOKEN` as a repository secret. The daily free quota is finite; when it is unavailable, English uses the template. French generation stops instead of silently substituting an unreviewed translation. Do not add a paid plan for this project.

## 5. Activate automatic publishing

First complete at least one successful review workflow. Then add the tokens only in GitHub Actions secrets, confirm private YouTube uploads are intended, enable only the platform variables you connected, and set `AUTO_PUBLISH=true`. This switch authorizes the daily workflow to publish approved quality-passed videos. Turn it back to `false` at any time to return to review-only mode.

