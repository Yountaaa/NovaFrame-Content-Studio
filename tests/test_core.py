from __future__ import annotations

import json
import os
import shutil
import unittest
import wave
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

from novaframe.captions import write_srt
from novaframe.db import Database, video_key
from novaframe.pipeline import clear_instagram_media, generate, publish_ready, stage_instagram_media
from novaframe.publish import instagram, youtube
from novaframe.quality import _check_audio, _check_subtitles, _title_matches_narration, validate_video
from novaframe.settings import _resolve_project_root, read_config
from novaframe.sources import discover_official_candidates, load_seed_ideas, parse_feed
from novaframe.voice import synthesize
from novaframe.visuals import draw_visual_frame
from novaframe.writer import ScriptError, build_script


ROOT = Path(__file__).resolve().parents[1]
TEST_TEMP_ROOT = ROOT / "work" / "test-temp"
TEST_TEMP_ROOT.mkdir(parents=True, exist_ok=True)


@contextmanager
def project_temp_dir():
    path = TEST_TEMP_ROOT / uuid4().hex
    path.mkdir()
    try:
        yield str(path)
    finally:
        shutil.rmtree(path)


class SourceAndScriptTests(unittest.TestCase):
    def test_project_root_uses_the_github_checkout_directory(self):
        with project_temp_dir() as temp:
            expected = Path(temp).resolve()
            with patch.dict(os.environ, {"NOVAFRAME_PROJECT_ROOT": "", "GITHUB_WORKSPACE": str(expected)}):
                self.assertEqual(_resolve_project_root(), expected)

    def test_ten_source_linked_seeds_generate_distinct_short_scripts(self):
        ideas = load_seed_ideas(ROOT / "data" / "seed_ideas.json")
        self.assertEqual(len(ideas), 10)
        scripts = [build_script(idea, language="en", use_ai=False) for idea in ideas]
        self.assertEqual(len({script["text"] for script in scripts}), 10)
        self.assertTrue(all(script["word_count"] <= 105 for script in scripts))
        self.assertTrue(all(script["source_url"].startswith("https://") for script in scripts))
        self.assertTrue(all(script["claims"] and script["claims"][0]["source_url"] == script["source_url"] for script in scripts))
        for idea, script in zip(ideas, scripts):
            self.assertTrue(_title_matches_narration(idea["title"], script["text"]), idea["title"])

    def test_french_is_explicitly_blocked_until_translation_service_is_connected(self):
        idea = load_seed_ideas(ROOT / "data" / "seed_ideas.json")[0]
        with self.assertRaisesRegex(ScriptError, "Workers AI connection"):
            build_script(idea, language="fr", use_ai=False)

    def test_rss_parser_filters_unapproved_domains(self):
        summary = "A verified report with enough supporting detail to pass the minimum summary length and provide useful context for a short educational video."
        payload = f"""<rss><channel>
          <item><title>New NASA report</title><link>https://science.nasa.gov/news/example</link><pubDate>Tue, 18 Dec 2026 12:00:00 GMT</pubDate><description>{summary}</description></item>
          <item><title>Insecure mirror</title><link>http://science.nasa.gov/news/insecure</link><description>{summary}</description></item>
          <item><title>Fake mirror</title><link>https://nasa.gov.attacker.example/story</link><description>{summary}</description></item>
        </channel></rss>""".encode()
        ideas = parse_feed(payload, "NASA", "space")
        self.assertEqual(len(ideas), 1)
        self.assertEqual(ideas[0]["title"], "New NASA report")
        self.assertEqual(ideas[0]["source_date"], "2026-12-18")
        self.assertTrue(ideas[0]["consulted_at"])

    def test_discovery_continues_when_all_official_feeds_are_unavailable(self):
        from urllib.error import URLError
        with patch("novaframe.sources.urllib.request.urlopen", side_effect=URLError("offline")):
            ideas, errors = discover_official_candidates(timeout=0.01)
        self.assertEqual(ideas, [])
        self.assertEqual(len(errors), 4)

    def test_seed_source_host_validation_rejects_lookalike_domain(self):
        with project_temp_dir() as temp:
            path = Path(temp) / "bad.json"
            path.write_text(json.dumps([{"id": "bad", "source_url": "https://nasa.gov.example/"}]))
            with self.assertRaisesRegex(ValueError, "unapproved"):
                load_seed_ideas(path)


class ScriptAndVisualTests(unittest.TestCase):
    def test_subtitles_stay_in_two_lines_and_finish_at_audio_duration(self):
        with project_temp_dir() as temp:
            path = Path(temp) / "captions.srt"
            cues = write_srt("A clear first sentence. A second sentence with enough words to wrap neatly on a phone screen.", 8.0, path)
            self.assertEqual(cues[-1]["end"], 8.0)
            self.assertEqual(_check_subtitles(path, 8.0), len(cues))
            for cue in cues:
                lines = str(cue["text"]).splitlines()
                self.assertLessEqual(len(lines), 2)
                self.assertTrue(all(len(line) <= 30 for line in lines))

    def test_subtitles_split_when_greedy_wrapping_would_create_three_lines(self):
        with project_temp_dir() as temp:
            path = Path(temp) / "captions.srt"
            text = " ".join(["abcdefghij"] * 10)
            cues = write_srt(text, 12.0, path)
            self.assertGreater(len(cues), 1)
            self.assertEqual(" ".join(cue["text"].replace("\n", " ") for cue in cues), text)
            self.assertEqual(_check_subtitles(path, 12.0), len(cues))

    def test_all_sample_scripts_fit_the_mobile_subtitle_safe_area(self):
        ideas = load_seed_ideas(ROOT / "data" / "seed_ideas.json")
        with project_temp_dir() as temp:
            for index, idea in enumerate(ideas):
                script = build_script(idea, language="en", use_ai=False)
                path = Path(temp) / f"sample-{index}.srt"
                cues = write_srt(script["text"], 35.0, path)
                self.assertTrue(all(len(cue["text"].splitlines()) <= 2 for cue in cues), idea["title"])
                _check_subtitles(path, 35.0)

    def test_procedural_frame_is_animated_and_has_expected_rgb_dimensions(self):
        idea = {"visual": "rings"}
        first = draw_visual_frame(idea, 0, 12, 42)
        second = draw_visual_frame(idea, 6, 12, 42)
        self.assertEqual(len(first), 540 * 960 * 3)
        self.assertNotEqual(first, second)

    def test_voice_adapter_reads_generated_wav_and_selects_english_model(self):
        with project_temp_dir() as temp:
            target = Path(temp) / "voice.wav"

            def fake_run(command, **_kwargs):
                output_index = command.index("-f") + 1
                with wave.open(command[output_index], "wb") as output:
                    output.setnchannels(1)
                    output.setsampwidth(2)
                    output.setframerate(16000)
                    output.writeframes(b"\x01\x00" * 16000)
                return SimpleNamespace(returncode=0, stderr="")

            with patch("novaframe.voice.ensure_voice"), patch("novaframe.voice.subprocess.run", side_effect=fake_run) as runner:
                seconds = synthesize("A short spoken test.", target, language="en", model_dir=Path(temp) / "models")
            self.assertEqual(seconds, 1.0)
            self.assertIn("en_US-joe-medium", runner.call_args.args[0])
            self.assertTrue(target.is_file())


class QualityAndDatabaseTests(unittest.TestCase):
    def test_database_context_closes_its_file_handle(self):
        with project_temp_dir() as temp:
            database = Database(Path(temp) / "state.sqlite3")
            connection = database.connect()
            with connection as current:
                current.execute("SELECT 1")
            with self.assertRaises(Exception):
                connection.execute("SELECT 1")

    def test_audio_checker_detects_non_silent_wave(self):
        with project_temp_dir() as temp:
            path = Path(temp) / "speech.wav"
            with wave.open(str(path), "wb") as output:
                output.setnchannels(1)
                output.setsampwidth(2)
                output.setframerate(16000)
                output.writeframes(b"\x00\x02" * 16000)
            duration, audible = _check_audio(path)
            self.assertEqual(duration, 1.0)
            self.assertTrue(audible)

    def test_quality_gate_checks_the_requested_frame_rate(self):
        with project_temp_dir() as temp:
            base = Path(temp)
            video = base / "sample.mp4"
            video.write_bytes(b"x" * 11_000)
            wav = base / "sample.wav"
            with wave.open(str(wav), "wb") as output:
                output.setnchannels(1)
                output.setsampwidth(2)
                output.setframerate(16000)
                output.writeframes(b"\x00\x02" * (16000 * 10))
            subtitles = base / "sample.srt"
            write_srt("Venus rotates slowly around the Sun. This verified fact is ready for a short educational video.", 10, subtitles)
            probe = {"streams": [
                {"codec_type": "video", "codec_name": "h264", "width": 270, "height": 480, "r_frame_rate": "12/1"},
                {"codec_type": "audio", "codec_name": "aac"},
            ], "format": {"duration": "10"}}
            script = {"text": "Venus rotates slowly around the Sun. This verified fact is ready for a short educational video."}
            idea = {"title": "Venus rotates slowly", "source_url": "https://science.nasa.gov/venus/"}
            with patch("novaframe.quality._probe", return_value=probe), patch("novaframe.quality.subprocess.run", return_value=SimpleNamespace(returncode=0, stderr="")):
                report = validate_video(video, wav, subtitles, script, idea, width=270, height=480, fps=12)
            self.assertTrue(report["ok"])
            self.assertEqual(report["duration"], 10.0)

    def test_quality_gate_rejects_an_unexpected_frame_rate(self):
        with project_temp_dir() as temp:
            base = Path(temp)
            video = base / "sample.mp4"
            video.write_bytes(b"x" * 11_000)
            with patch("novaframe.quality._probe", return_value={"streams": [
                {"codec_type": "video", "codec_name": "h264", "width": 270, "height": 480, "r_frame_rate": "30/1"},
                {"codec_type": "audio", "codec_name": "aac"},
            ]}):
                with self.assertRaisesRegex(ValueError, "Unsupported frame rate"):
                    validate_video(video, base / "unused.wav", base / "unused.srt", {"text": "Venus rotates slowly around the Sun and this sentence has enough words."}, {"title": "Venus rotates", "source_url": "https://science.nasa.gov/venus/"}, width=270, height=480, fps=12)

    def test_stable_video_key_and_database_insert_are_idempotent(self):
        with project_temp_dir() as temp:
            db = Database(Path(temp) / "runtime" / "state.sqlite3")
            idea = load_seed_ideas(ROOT / "data" / "seed_ideas.json")[0]
            idea["source_date"] = "2026-12-01"
            idea["consulted_at"] = "2026-12-19T09:00:00+00:00"
            script = build_script(idea, use_ai=False)
            key = video_key(idea["id"], "en", script["text"])
            self.assertEqual(key, video_key(idea["id"], "en", script["text"]))
            db.start_run("test-run", 1)
            db.save_idea(idea)
            video = {"id": key, "idea_id": idea["id"], "run_id": "test-run", "language": "en", "title": script["title"], "script": script, "path": Path(temp) / "output.mp4"}
            self.assertTrue(db.save_video(video))
            self.assertFalse(db.save_video(video))
            db.update_video(key, status="ready", path=str(video["path"]))
            db.save_publication(key, "youtube", "published", "remote-id", "https://youtu.be/remote-id")
            db.save_metric(key, "youtube", "viewCount", 19)
            dashboard = db.dashboard_data()
            self.assertEqual(dashboard["counts"]["ready"], 1)
            self.assertEqual(dashboard["counts"]["published"], 1)
            self.assertEqual(dashboard["videos"][0]["metrics"]["youtube"]["viewCount"], 19)
            self.assertEqual(dashboard["videos"][0]["source_date"], "2026-12-01")
            self.assertEqual(dashboard["videos"][0]["consulted_at"], "2026-12-19T09:00:00+00:00")
            db.checkpoint()

    def test_publication_claim_reserves_a_slot_against_another_worker(self):
        with project_temp_dir() as temp:
            db = Database(Path(temp) / "state.sqlite3")
            ideas = load_seed_ideas(ROOT / "data" / "seed_ideas.json")[:2]
            db.start_run("claim-run", 2)
            for index, idea in enumerate(ideas):
                db.save_idea(idea)
                script = build_script(idea, use_ai=False)
                db.save_video({"id": f"claim-{index}", "idea_id": idea["id"], "run_id": "claim-run", "language": "en", "title": script["title"], "script": script, "path": "unused.mp4"})
            self.assertTrue(db.claim_publication("claim-0", "youtube", daily_limit=1))
            self.assertFalse(db.claim_publication("claim-0", "youtube", daily_limit=1))
            self.assertFalse(db.claim_publication("claim-1", "youtube", daily_limit=1))
            db.save_publication("claim-0", "youtube", "failed", error="temporary failure")
            self.assertTrue(db.claim_publication("claim-0", "youtube", daily_limit=1))

    def test_publish_dry_run_never_calls_platform_or_changes_publication_state(self):
        with project_temp_dir() as temp:
            root = Path(temp)
            (root / "config.toml").write_bytes((ROOT / "config.toml").read_bytes())
            (root / "data").mkdir()
            (root / "data" / "seed_ideas.json").write_bytes((ROOT / "data" / "seed_ideas.json").read_bytes())
            (root / "site").mkdir()
            idea = load_seed_ideas(ROOT / "data" / "seed_ideas.json")[0]
            script = build_script(idea, use_ai=False)
            out = root / "output"
            out.mkdir()
            video_path = out / "reviewed.mp4"
            video_path.write_bytes(b"validated file placeholder")
            env = {"NOVAFRAME_RUNTIME_DIR": str(root / "runtime"), "NOVAFRAME_OUTPUT_DIR": str(out),
                   "NOVAFRAME_QUARANTINE_DIR": str(root / "quarantine"), "PUBLISH_ENABLED": "false", "YOUTUBE_ENABLED": "true"}
            with patch.dict(os.environ, env, clear=False):
                db = Database(root / "runtime" / "novaframe.sqlite3")
                db.start_run("dry-run", 1)
                db.save_idea(idea)
                db.save_video({"id": "dry-video", "idea_id": idea["id"], "run_id": "dry-run", "language": "en", "title": script["title"], "script": script, "path": video_path})
                db.update_video("dry-video", status="ready", path=str(video_path))
                with patch("novaframe.publish.youtube.publish_video", side_effect=AssertionError("platform must not be contacted")):
                    result = publish_ready("youtube", root=root, dry_run=True)
                self.assertEqual(result["mode"], "simulation_only")
                self.assertEqual(result["outcomes"][0]["status"], "would_publish")
                self.assertIsNone(db.publication("dry-video", "youtube"))


class SafetyAndPipelineTests(unittest.TestCase):
    def test_youtube_upload_marks_synthetic_media(self):
        with project_temp_dir() as temp:
            video_path = Path(temp) / "sample.mp4"
            video_path.write_bytes(b"video")
            request = Mock()
            request.next_chunk.side_effect = [(None, {"id": "yt-video"})]
            endpoint = Mock()
            endpoint.insert.return_value = request
            service = SimpleNamespace(videos=lambda: endpoint)
            script = {"title": "A science short", "text": "A short science explanation with a verified source and useful context.", "summary": "A verified science summary.", "source_url": "https://science.nasa.gov/example"}
            with patch.dict(os.environ, {"PUBLISH_ENABLED": "true"}, clear=False), \
                    patch("novaframe.publish.youtube._service", return_value=(service, Mock())), \
                    patch("novaframe.publish.youtube._existing_uploads", return_value=None):
                youtube.publish_video({"id": "synthetic001", "path": str(video_path)}, script)
            body = endpoint.insert.call_args.kwargs["body"]
            self.assertTrue(body["status"]["containsSyntheticMedia"])

    def test_instagram_reel_sets_ai_generated_flag(self):
        with project_temp_dir() as temp:
            video_path = Path(temp) / "sample.mp4"
            video_path.write_bytes(b"video")
            script = {"title": "A science short", "text": "A short science explanation with a verified source and useful context.", "summary": "A verified science summary.", "source_url": "https://science.nasa.gov/example"}
            calls = [
                {"id": "container-1"}, {"status_code": "FINISHED"}, {"id": "ig-video"},
                {"id": "ig-video", "permalink": "https://instagram.com/reel/ig-video"},
            ]
            with patch.dict(os.environ, {"PUBLISH_ENABLED": "true", "INSTAGRAM_MEDIA_BASE_URL": "https://example.invalid/media"}, clear=False), \
                    patch("novaframe.publish.instagram._credentials", return_value=("token", "user")), \
                    patch("novaframe.publish.instagram._enforce_publishing_limit"), \
                    patch("novaframe.publish.instagram._recent_reels", return_value=None), \
                    patch("novaframe.publish.instagram._call", side_effect=calls) as api_call, \
                    patch("novaframe.publish.instagram.time.sleep"):
                instagram.publish_reel({"id": "synthetic002", "path": str(video_path)}, script)
            create_params = api_call.call_args_list[0].args[3]
            self.assertEqual(create_params["is_ai_generated"], "true")

    def test_manual_sample_workflow_is_never_eligible_to_publish(self):
        workflow = (ROOT / ".github" / "workflows" / "daily.yml").read_text(encoding="utf-8")
        guard = "inputs.sample != true && (github.event_name == 'schedule' || inputs.publish == true)"
        self.assertEqual(workflow.count(guard), 5)
        self.assertIn("default: false", workflow.split("      publish:", 1)[1].split("permissions:", 1)[0])

    def test_diagnostics_check_credentials_without_exposing_values(self):
        from novaframe.diagnostics import diagnose
        with project_temp_dir() as temp:
            root = Path(temp)
            (root / "config.toml").write_bytes((ROOT / "config.toml").read_bytes())
            (root / "data").mkdir()
            (root / "data" / "seed_ideas.json").write_bytes((ROOT / "data" / "seed_ideas.json").read_bytes())
            env = {
                "YOUTUBE_TOKEN_JSON": json.dumps({"refresh_token": "credential-value-must-not-appear", "scopes": [
                    "https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly",
                ]}),
                "PUBLISH_ENABLED": "true",
                "YOUTUBE_ENABLED": "true",
                "NOVAFRAME_RUNTIME_DIR": str(root / "runtime"),
                "NOVAFRAME_OUTPUT_DIR": str(root / "output"),
                "NOVAFRAME_QUARANTINE_DIR": str(root / "quarantine"),
            }
            with patch.dict(os.environ, env, clear=False), \
                    patch("novaframe.diagnostics.importlib.util.find_spec", return_value=object()), \
                    patch("novaframe.diagnostics._available", return_value=True):
                report = diagnose(root)
            safe_report = json.dumps(report)
            self.assertTrue(report["credential_presence"]["YouTube credential present"])
            self.assertEqual(report["status"], "ready")
            self.assertNotIn("credential-value-must-not-appear", safe_report)

    def test_review_mode_does_not_publish_without_explicit_opt_in(self):
        with project_temp_dir() as temp:
            root = Path(temp)
            (root / "config.toml").write_bytes((ROOT / "config.toml").read_bytes())
            with patch.dict(os.environ, {"PUBLISH_ENABLED": "false", "NOVAFRAME_RUNTIME_DIR": str(root / "runtime"), "NOVAFRAME_OUTPUT_DIR": str(root / "output"), "NOVAFRAME_QUARANTINE_DIR": str(root / "quarantine")}, clear=False):
                with self.assertRaisesRegex(RuntimeError, "locked"):
                    from novaframe.pipeline import publish_ready
                    publish_ready("youtube", root=root)

    def test_generation_retries_and_quarantines_audio_failure(self):
        with project_temp_dir() as temp:
            root = Path(temp)
            (root / "config.toml").write_bytes((ROOT / "config.toml").read_bytes())
            (root / "data").mkdir()
            (root / "data" / "seed_ideas.json").write_bytes((ROOT / "data" / "seed_ideas.json").read_bytes())
            env = {
                "NOVAFRAME_RUNTIME_DIR": str(root / "runtime"),
                "NOVAFRAME_OUTPUT_DIR": str(root / "output"),
                "NOVAFRAME_QUARANTINE_DIR": str(root / "quarantine"),
                "NOVAFRAME_WORK_DIR": str(root / "runtime" / "work"),
                "NOVAFRAME_TEST_RENDER": "false",
            }
            with patch.dict(os.environ, env, clear=False), patch("novaframe.pipeline.synthesize", side_effect=RuntimeError("mock audio failure")):
                report = generate(1, sample=True, language="en", root=root)
            self.assertEqual(report["status"], "blocked")
            state = Database(root / "runtime" / "novaframe.sqlite3")
            with state.connect() as connection:
                row = connection.execute("SELECT status,attempts,error FROM videos").fetchone()
            self.assertEqual(row["status"], "quarantined")
            self.assertEqual(row["attempts"], 3)
            self.assertIn("mock audio failure", row["error"])
            self.assertTrue((root / "reports" / "latest.json").is_file())

    def test_quarantined_video_can_retry_on_a_later_run(self):
        with project_temp_dir() as temp:
            root = Path(temp)
            (root / "config.toml").write_bytes((ROOT / "config.toml").read_bytes())
            (root / "data").mkdir()
            (root / "site").mkdir()
            (root / "data" / "seed_ideas.json").write_bytes((ROOT / "data" / "seed_ideas.json").read_bytes())
            env = {
                "NOVAFRAME_RUNTIME_DIR": str(root / "runtime"),
                "NOVAFRAME_OUTPUT_DIR": str(root / "output"),
                "NOVAFRAME_QUARANTINE_DIR": str(root / "quarantine"),
                "NOVAFRAME_WORK_DIR": str(root / "runtime" / "work"),
            }
            with patch.dict(os.environ, env, clear=False), \
                    patch("novaframe.pipeline._run_id", side_effect=["failed-run", "recovery-run"]), \
                    patch("novaframe.pipeline.synthesize", side_effect=RuntimeError("temporary voice outage")):
                first = generate(1, sample=True, language="en", root=root)
            self.assertEqual(first["status"], "blocked")

            def fake_render(_idea, _script, _wav, output_path, _work, **_kwargs):
                output_path.parent.mkdir(parents=True, exist_ok=True)
                output_path.write_bytes(b"simulated mp4" * 1000)
                return {"duration": 30.0, "frame_count": 900, "fps": 30, "width": 1080, "height": 1920}

            with patch.dict(os.environ, env, clear=False), \
                    patch("novaframe.pipeline.synthesize", return_value=30.0), \
                    patch("novaframe.pipeline.render_video", side_effect=fake_render), \
                    patch("novaframe.pipeline.validate_video", return_value={"ok": True, "duration": 30.0, "width": 1080, "height": 1920, "subtitle_cues": 4}):
                recovered = generate(1, sample=True, language="en", root=root)
            self.assertEqual(recovered["created"], 1)
            state = Database(root / "runtime" / "novaframe.sqlite3")
            with state.connect() as connection:
                row = connection.execute("SELECT status,attempts FROM videos").fetchone()
            self.assertEqual(row["status"], "ready")
            self.assertEqual(row["attempts"], 4)

    def test_ten_video_review_run_simulates_a_full_daily_batch(self):
        with project_temp_dir() as temp:
            root = Path(temp)
            (root / "config.toml").write_bytes((ROOT / "config.toml").read_bytes())
            (root / "data").mkdir()
            (root / "site").mkdir()
            (root / "data" / "seed_ideas.json").write_bytes((ROOT / "data" / "seed_ideas.json").read_bytes())
            env = {
                "NOVAFRAME_RUNTIME_DIR": str(root / "runtime"),
                "NOVAFRAME_OUTPUT_DIR": str(root / "output"),
                "NOVAFRAME_QUARANTINE_DIR": str(root / "quarantine"),
                "NOVAFRAME_WORK_DIR": str(root / "runtime" / "work"),
                "NOVAFRAME_TEST_RENDER": "false",
                "PUBLISH_ENABLED": "false",
            }

            def fake_render(_idea, _script, _wav, output_path, _work, **_kwargs):
                output_path.parent.mkdir(parents=True, exist_ok=True)
                output_path.write_bytes(b"simulated mp4" * 1000)
                return {"duration": 30.0, "frame_count": 900, "fps": 30, "width": 1080, "height": 1920}

            with patch.dict(os.environ, env, clear=False), \
                    patch("novaframe.pipeline._run_id", return_value="simulated-day-1"), \
                    patch("novaframe.pipeline.synthesize", return_value=30.0), \
                    patch("novaframe.pipeline.render_video", side_effect=fake_render), \
                    patch("novaframe.pipeline.validate_video", return_value={"ok": True, "duration": 30.0, "width": 1080, "height": 1920, "subtitle_cues": 4}):
                report = generate(10, sample=True, language="en", root=root)
            self.assertEqual(report["status"], "completed")
            self.assertEqual(report["created"], 10)
            state = Database(root / "runtime" / "novaframe.sqlite3")
            self.assertEqual(state.dashboard_data()["counts"]["ready"], 10)
            self.assertEqual(len(list((root / "output").glob("*.mp4"))), 10)
            with patch.dict(os.environ, env, clear=False), patch("novaframe.pipeline.render_video") as render_again:
                second = generate(10, sample=True, language="en", root=root)
            self.assertEqual(second["effective_target"], 0)
            self.assertEqual(second["status"], "blocked")
            render_again.assert_not_called()

    def test_publication_records_two_platforms_and_skips_duplicate_retry(self):
        with project_temp_dir() as temp:
            root = Path(temp)
            (root / "config.toml").write_bytes((ROOT / "config.toml").read_bytes())
            (root / "site").mkdir()
            idea = load_seed_ideas(ROOT / "data" / "seed_ideas.json")[0]
            script = build_script(idea, use_ai=False)
            env = {
                "NOVAFRAME_RUNTIME_DIR": str(root / "runtime"),
                "NOVAFRAME_OUTPUT_DIR": str(root / "output"),
                "NOVAFRAME_QUARANTINE_DIR": str(root / "quarantine"),
                "PUBLISH_ENABLED": "true",
                "YOUTUBE_ENABLED": "true",
                "INSTAGRAM_ENABLED": "true",
            }
            with patch.dict(os.environ, env, clear=False):
                state = Database(root / "runtime" / "novaframe.sqlite3")
                state.start_run("publish-run", 1)
                state.save_idea(idea)
                output = root / "output" / "reviewed.mp4"
                output.parent.mkdir(parents=True)
                output.write_bytes(b"reviewed media")
                state.save_video({"id": "reviewed1234", "idea_id": idea["id"], "run_id": "publish-run", "language": "en", "title": script["title"], "script": script, "path": output})
                state.update_video("reviewed1234", status="ready", path=str(output))
                with patch("novaframe.publish.youtube.publish_video", return_value={"id": "yt-id", "url": "https://youtube.com/shorts/yt-id"}) as youtube_post, \
                        patch("novaframe.publish.instagram.publish_reel", return_value={"id": "ig-id", "url": "https://instagram.com/reel/ig-id"}) as instagram_post:
                    self.assertEqual(publish_ready("youtube", root=root)["outcomes"][0]["status"], "published")
                    self.assertEqual(publish_ready("instagram", root=root)["outcomes"][0]["status"], "published")
                    self.assertEqual(publish_ready("youtube", root=root)["outcomes"], [])
                    self.assertEqual(publish_ready("instagram", root=root)["outcomes"], [])
                    youtube_post.assert_called_once()
                    instagram_post.assert_called_once()
                counts = state.dashboard_data()["counts"]
                self.assertEqual(counts["published"], 2)
                self.assertEqual(counts["published_videos"], 1)

    def test_temporary_publication_failure_is_retried_on_the_next_run(self):
        with project_temp_dir() as temp:
            root = Path(temp)
            (root / "config.toml").write_bytes((ROOT / "config.toml").read_bytes())
            (root / "site").mkdir()
            idea = load_seed_ideas(ROOT / "data" / "seed_ideas.json")[0]
            script = build_script(idea, use_ai=False)
            env = {
                "NOVAFRAME_RUNTIME_DIR": str(root / "runtime"),
                "NOVAFRAME_OUTPUT_DIR": str(root / "output"),
                "NOVAFRAME_QUARANTINE_DIR": str(root / "quarantine"),
                "PUBLISH_ENABLED": "true",
                "YOUTUBE_ENABLED": "true",
            }
            with patch.dict(os.environ, env, clear=False):
                state = Database(root / "runtime" / "novaframe.sqlite3")
                state.start_run("retry-run", 1)
                state.save_idea(idea)
                output = root / "output" / "retry.mp4"
                output.parent.mkdir(parents=True)
                output.write_bytes(b"reviewed media")
                state.save_video({"id": "retry5678", "idea_id": idea["id"], "run_id": "retry-run", "language": "en", "title": script["title"], "script": script, "path": output})
                state.update_video("retry5678", status="ready", path=str(output))
                with patch("novaframe.publish.youtube.publish_video", side_effect=[RuntimeError("temporary outage"), {"id": "yt-recovered", "url": "https://youtube.com/shorts/yt-recovered"}]) as sender:
                    first = publish_ready("youtube", root=root)
                    self.assertEqual(first["outcomes"][0]["status"], "failed")
                    with state.connect() as connection:
                        row = connection.execute("SELECT status FROM videos WHERE id='retry5678'").fetchone()
                    self.assertEqual(row["status"], "ready")
                    second = publish_ready("youtube", root=root)
                    self.assertEqual(second["outcomes"][0]["status"], "published")
                    self.assertEqual(sender.call_count, 2)

    def test_temporary_instagram_page_contains_only_unpublished_videos(self):
        with project_temp_dir() as temp:
            root = Path(temp)
            (root / "config.toml").write_bytes((ROOT / "config.toml").read_bytes())
            (root / "site").mkdir()
            with patch.dict(os.environ, {"NOVAFRAME_RUNTIME_DIR": str(root / "runtime"), "NOVAFRAME_OUTPUT_DIR": str(root / "output"), "NOVAFRAME_QUARANTINE_DIR": str(root / "quarantine")}, clear=False):
                db = Database(root / "runtime" / "novaframe.sqlite3")
                idea = load_seed_ideas(ROOT / "data" / "seed_ideas.json")[0]
                db.start_run("stage-run", 1)
                db.save_idea(idea)
                path = root / "output" / "sample.mp4"
                path.parent.mkdir(parents=True)
                path.write_bytes(b"mp4 data")
                db.save_video({"id": "ab123", "idea_id": idea["id"], "run_id": "stage-run", "language": "en", "title": idea["title"], "script": {"text": idea["fact"]}, "path": path})
                db.update_video("ab123", status="ready", path=str(path))
                staged = stage_instagram_media(root=root)
                self.assertEqual(staged["count"], 1)
                self.assertTrue((root / "site" / "media" / "ab123.mp4").is_file())
                cleared = clear_instagram_media(root=root)
                self.assertEqual(cleared["removed"], 1)
                self.assertFalse((root / "site" / "media" / "ab123.mp4").exists())

    def test_platform_adapters_refuse_unconfigured_connections(self):
        with patch.dict(os.environ, {"YOUTUBE_TOKEN_JSON": "", "INSTAGRAM_ACCESS_TOKEN": "", "INSTAGRAM_USER_ID": ""}, clear=False):
            with self.assertRaisesRegex(RuntimeError, "not configured"):
                youtube._service()
            with self.assertRaisesRegex(RuntimeError, "required"):
                instagram._credentials()


if __name__ == "__main__":
    unittest.main()
