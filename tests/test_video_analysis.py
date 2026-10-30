"""Offline regression tests: provider replies are mocked, media preparation uses real ffmpeg."""
import copy
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from pydantic import ValidationError

KIT = Path(__file__).resolve().parents[1]
SCRIPTS = KIT / "skills/arcane-forge-game-agent/scripts"
sys.path.insert(0, str(SCRIPTS))
from video_analysis.artifacts import PendingRequest, atomic_json, atomic_text, fingerprint, operation_lock
from video_analysis.config import ConfigurationError, VideoConfig, inside_workspace, load_config
from video_analysis.media import (MediaError, PreparedVideo, Segment, as_data_url, data_url_size,
                                  download_public_video, prepare_video, provenance_url, sha256_file)
from video_analysis.provider import (AnalysisNeedsReview, DoubaoVideoProvider, PROMPT_VERSION,
                                     ProviderFailure, normalize_content)
from video_analysis.schemas import AnalysisContent, VideoAnalysis
from render_docs import render_existing


def evidence(end=19.34):
    return {
        "observed_in_video": [{"claim_id": "OBS001", "start_seconds": 0, "end_seconds": end,
                               "detail": "Launcher sends a ball toward blocks; visible blocks merge.", "categories": ["loop", "entities"]}],
        "likely_inferred": [{"claim_id": "INF001", "start_seconds": 0, "end_seconds": end,
                             "detail": "Aiming likely controls the launch direction."}],
        "speculative_extension": [{"claim_id": "SPEC001", "start_seconds": 0, "end_seconds": end,
                                    "detail": "A rotating shield could change timing."}],
        "core_loop": [{"detail": "Launch, hit blocks, merge.", "evidence_refs": ["OBS001"]}],
        "controls": [{"detail": "Aiming likely controls launch direction.", "evidence_refs": ["INF001"]}],
        "uncertainties": ["Failure and long-term progression are not established by this short clip."],
    }


def reply(content=None, *, finish="stop"):
    return {"choices": [{"message": {"content": json.dumps(content or evidence())}, "finish_reason": finish}],
            "usage": {"prompt_tokens": 150, "completion_tokens": 100, "total_tokens": 250}}


def provider(tmp_path, responses):
    requests = []
    def handle(request):
        requests.append(json.loads(request.content))
        value = responses[len(requests) - 1]
        if isinstance(value, Exception):
            raise value
        return httpx.Response(value[0], json=value[1])
    config = VideoConfig(tmp_path, "SECRET_SENTINEL_001", "test")
    return DoubaoVideoProvider(config, client=httpx.Client(transport=httpx.MockTransport(handle))), requests


def prepared(tmp_path, count=1):
    source = tmp_path / "sample.mp4"
    source.write_bytes(b"fake media only for mocked transport")
    duration = 19.34 * count
    return PreparedVideo(source, tuple(Segment(source, i * 19.34, 19.34, 19.4) for i in range(count)), duration, sha256_file(source))


def test_config_file_precedes_environment_even_across_aliases(tmp_path):
    selected = tmp_path / "keys with spaces.env"
    selected.write_text("DOUBAO_API_KEY=file-secret\nIGNORED=$(touch not-executed)\n")
    cfg = load_config(tmp_path, selected, environ={"ARK_API_KEY": "env-secret"})
    assert cfg.api_key == "file-secret"
    assert cfg.key_source == "selected_env_file"
    assert "file-secret" not in repr(cfg) + json.dumps(cfg.public_status())
    assert not (tmp_path / "not-executed").exists()


@pytest.mark.parametrize("settings", [{"DOUBAO_VIDEO_MODEL": "gpt-5.6-terra"},
    {"DOUBAO_ARK_BASE_URL": "https://secret@example.com/api"}, {"DOUBAO_ARK_BASE_URL": "http://example.com"}])
def test_invalid_provider_config_never_falls_back(tmp_path, settings):
    with pytest.raises(ConfigurationError):
        load_config(tmp_path, environ=settings)


def test_missing_config_and_destination(tmp_path):
    with pytest.raises(ConfigurationError):
        load_config(tmp_path, tmp_path / "missing", environ={})
    with pytest.raises(ConfigurationError):
        load_config("", environ={})
    assert load_config(tmp_path, environ={}).public_status()["status"] == "needs_configuration"
    with patch.object(Path, "read_text", side_effect=PermissionError("secret")):
        (tmp_path / "config").touch()
        with pytest.raises(ConfigurationError, match="cannot be read"):
            load_config(tmp_path, tmp_path / "config")


def test_workspace_escape_symlink_is_rejected(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / ".arcane-forge").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(ConfigurationError):
        inside_workspace(workspace, workspace / ".arcane-forge" / "analysis")


def test_relocated_status_without_site_packages_or_factory(tmp_path):
    install = tmp_path / "relocated skill with spaces"
    shutil.copytree(SCRIPTS, install, ignore=shutil.ignore_patterns("__pycache__"))
    workspace = tmp_path / "user selected game"
    workspace.mkdir()
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "ARK_API_KEY", "DOUBAO_API_KEY", "DOUBAO_VIDEO_MODEL", "DOUBAO_ARK_BASE_URL")}
    env["ARK_API_KEY"] = "STATUS_SECRET_SENTINEL"
    result = subprocess.run([sys.executable, "-S", str(install / "analyze_video.py"), "status", "--workspace", str(workspace)],
                            cwd=tmp_path, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["credential_configured"] is True
    assert "STATUS_SECRET_SENTINEL" not in result.stdout + result.stderr


def test_relocated_full_native_video_pipeline_and_resume(tmp_path):
    install = tmp_path / "relocated scripts with spaces"
    shutil.copytree(SCRIPTS, install, ignore=shutil.ignore_patterns("__pycache__"))
    game = tmp_path / "chosen workspace"
    game.mkdir()
    source = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=360x640:rate=30", "-t", "1", str(source)], check=True)
    script = '''import json, sys, httpx
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
from analyze_video import main
calls=[]
def handle(request):
    payload=json.loads(request.content)
    assert payload['model']=='doubao-seed-2-0-pro-260215'
    assert payload['messages'][1]['content'][1]['video_url']['url'].startswith('data:video/mp4;base64,')
    calls.append(payload)
    return httpx.Response(200,json=json.loads(sys.argv[4]))
client=httpx.Client(transport=httpx.MockTransport(handle))
args=['analyze','--workspace',sys.argv[2],'--video',sys.argv[3]]
with patch('video_analysis.provider.httpx.Client',return_value=client):
    assert main(args)==0
    assert main(args)==0
assert len(calls)==1
'''
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "DOUBAO_API_KEY", "DOUBAO_VIDEO_MODEL", "DOUBAO_ARK_BASE_URL")}
    env["ARK_API_KEY"] = "RELOCATED_SECRET_SENTINEL"
    process = subprocess.run([sys.executable, "-c", script, str(install), str(game), str(source), json.dumps(reply(evidence(1)))],
                             cwd=tmp_path, env=env, text=True, capture_output=True)
    assert process.returncode == 0, process.stdout + process.stderr
    assert '"cache_hit": true' in process.stdout
    assert "RELOCATED_SECRET_SENTINEL" not in process.stdout + process.stderr


@pytest.mark.parametrize("bad_end", [19.5, 100, float("nan"), float("inf"), -1])
def test_final_schema_strict_source_timestamps(bad_end):
    with pytest.raises(ValidationError):
        VideoAnalysis(analysis_id="test", source_sha256="hash", source_duration_seconds=19.34,
                      model="doubao-seed-2-0-pro-260215", prompt_version=PROMPT_VERSION, **evidence(bad_end))


def test_speculation_unknown_and_duplicate_ids_cannot_ground_summaries():
    for reference in ("SPEC001", "MISSING"):
        data = evidence()
        data["core_loop"][0]["evidence_refs"] = [reference]
        with pytest.raises(ValidationError):
            AnalysisContent.model_validate(data)
    data = evidence()
    data["likely_inferred"][0]["claim_id"] = "OBS001"
    with pytest.raises(ValidationError):
        AnalysisContent.model_validate(data)


def test_narrow_timestamp_normalization_not_global_tolerance():
    normalized, warnings = normalize_content(AnalysisContent.model_validate(evidence(19.4)), 19.34, 19.4)
    assert normalized.observed_in_video[0].end_seconds == 19.34 and warnings
    for end, uploaded in ((19.5, 19.4), (20, 21), (19.4, None)):
        with pytest.raises(AnalysisNeedsReview):
            normalize_content(AnalysisContent.model_validate(evidence(end)), 19.34, uploaded)


def test_native_video_success_cache_and_sanitized_artifacts(tmp_path):
    response = reply(evidence(19.4))
    response["debug"] = "SECRET_SENTINEL_001 data:video/mp4;base64,YWJjZA== Bearer token-secret"
    client, requests = provider(tmp_path, [(200, response)])
    media = prepared(tmp_path)
    first = client.analyze(media, tmp_path / "analysis", "identity")
    assert first.normalization_warnings
    assert client.analyze(media, tmp_path / "analysis", "identity") == first
    assert len(requests) == 1
    payload = requests[0]
    assert payload["model"] == "doubao-seed-2-0-pro-260215"
    assert payload["messages"][1]["content"][1]["type"] == "video_url"
    assert payload["messages"][1]["content"][1]["video_url"]["url"].startswith("data:video/mp4;base64,")
    text = "\n".join(p.read_text() for p in (tmp_path / "analysis").rglob("*") if p.is_file())
    for forbidden in ("SECRET_SENTINEL_001", "data:video/mp4;base64", "token-secret", "YWJjZA=="):
        assert forbidden not in text
    assert json.loads((tmp_path / "analysis/segment-001/usage.json").read_text())["total_tokens"] == 250


@pytest.mark.parametrize("status", [401, 403, 404, 429])
def test_provider_errors_no_fallback(tmp_path, status):
    client, calls = provider(tmp_path, [(status, {"error": "SECRET_SENTINEL_001"})])
    with pytest.raises(ProviderFailure, match=str(status)):
        client.analyze(prepared(tmp_path), tmp_path / "analysis", "id")
    assert len(calls) == 1
    assert "SECRET_SENTINEL_001" not in (tmp_path / "analysis/segment-001/response.txt").read_text()


def test_timeout_is_not_blindly_retried(tmp_path):
    client, calls = provider(tmp_path, [httpx.ReadTimeout("SECRET_SENTINEL_001")])
    media = prepared(tmp_path)
    with pytest.raises(ProviderFailure):
        client.analyze(media, tmp_path / "analysis", "id")
    with pytest.raises(PendingRequest):
        client.analyze(media, tmp_path / "analysis", "id")
    assert len(calls) == 1


@pytest.mark.parametrize("failure", ["malformed", "truncated", "timestamp"])
def test_one_repair_then_completed_result_reuse(tmp_path, failure):
    bad = reply()
    if failure == "malformed":
        bad["choices"][0]["message"]["content"] = "{malformed"
    elif failure == "truncated":
        bad["choices"][0]["finish_reason"] = "length"
    else:
        bad = reply(evidence(30))
    client, calls = provider(tmp_path, [(200, bad), (200, reply())])
    media = prepared(tmp_path)
    client.analyze(media, tmp_path / "analysis", "id")
    # Simulate a crash after completed provider calls but before the final artifact.
    (tmp_path / "analysis/analysis.json").unlink()
    client.analyze(media, tmp_path / "analysis", "id")
    assert len(calls) == 2
    assert (tmp_path / "analysis/segment-001/repair/prompt.txt").exists()


def test_failed_repair_needs_review_not_third_call(tmp_path):
    bad = reply(evidence(30))
    client, calls = provider(tmp_path, [(200, bad), (200, bad)])
    with pytest.raises(AnalysisNeedsReview, match="one repair"):
        client.analyze(prepared(tmp_path), tmp_path / "analysis", "id")
    assert len(calls) == 2 and not (tmp_path / "analysis/analysis.json").exists()


def test_partial_chunk_resume_and_doubao_synthesis(tmp_path):
    client, calls = provider(tmp_path, [(200, reply()), (429, {"error": "rate"}),
                                       (200, reply()), (200, reply(evidence(38.68)))])
    media = prepared(tmp_path, 2)
    with pytest.raises(ProviderFailure):
        client.analyze(media, tmp_path / "analysis", "id")
    assert not (tmp_path / "analysis/analysis.json").exists()
    result = client.analyze(media, tmp_path / "analysis", "id")
    assert len(calls) == 4 and client.cached_requests == 1
    assert result.source_duration_seconds == 38.68
    assert all(call["model"] == client.config.model for call in calls)
    assert len(calls[-1]["messages"][1]["content"]) == 1  # textual Doubao synthesis


def test_request_fingerprint_prevents_changed_request_reuse(tmp_path):
    client, calls = provider(tmp_path, [(200, reply())])
    client.post([{"role": "user", "content": "first"}], tmp_path / "request")
    with pytest.raises(AnalysisNeedsReview, match="fingerprint"):
        client.post([{"role": "user", "content": "changed"}], tmp_path / "request")
    assert len(calls) == 1


def test_atomic_artifacts_lock_and_pairing(tmp_path):
    destination = tmp_path / "a.json"
    atomic_json(destination, {"safe": True, "key": "local-secret"}, secrets=("local-secret",))
    assert json.loads(destination.read_text())["key"] == "[REDACTED]"
    with operation_lock(tmp_path / "operation"):
        with pytest.raises(PendingRequest):
            with operation_lock(tmp_path / "operation"):
                pass
    assert not list(tmp_path.rglob(".write-*"))
    md = tmp_path / "report.md"
    md.write_text('# Report\n\n<script>alert(1)</script>\n\n[unsafe](javascript:alert)\n\n|A|B|\n|-|-|\n|1|2|\n')
    html = render_existing(md).read_text()
    assert "<script>" not in html and 'href="javascript:' not in html
    assert "color-scheme:dark" in html and "<table>" in html
    assert md.exists()


def test_render_preserves_auth_placeholders_and_links_browser_companions(tmp_path):
    md = tmp_path / "setup.md"
    md.write_text('''# Setup

`apikey: {SUPABASE_ANON_KEY}` and `Authorization: Bearer <token>`

[API](references/backend-api.md#auth)
[Official](https://example.com/guide.md)
''')
    rendered = render_existing(md).read_text()
    assert "SUPABASE_ANON_KEY" in rendered and "Bearer &lt;token&gt;" in rendered
    assert "[REDACTED]" not in rendered
    assert 'href="references/backend-api.html#auth"' in rendered
    assert 'href="https://example.com/guide.md"' in rendered


def test_download_redirect_rejects_private_host_before_contact(tmp_path):
    visited = []
    def handle(request):
        visited.append(str(request.url))
        return httpx.Response(302, headers={"location": "http://127.0.0.1/private"})
    def addresses(host, port, **kwargs):
        return [(2, 1, 6, "", ("127.0.0.1" if host == "127.0.0.1" else "93.184.216.34", port))]
    with patch("video_analysis.media.socket.getaddrinfo", side_effect=addresses):
        with pytest.raises(MediaError, match="Private"):
            download_public_video("https://public.example/clip", tmp_path / "clip.mp4",
                                  client=httpx.Client(transport=httpx.MockTransport(handle)))
    assert visited == ["https://public.example/clip"]
    assert not (tmp_path / "clip.mp4").exists()


def test_download_inaccessible_and_collision_preserve_existing(tmp_path):
    destination = tmp_path / "original.mp4"
    destination.write_bytes(b"user-file")
    with pytest.raises(MediaError, match="already exists"):
        download_public_video("https://public.example/clip", destination)
    assert destination.read_bytes() == b"user-file"


def test_inaccessible_video_and_query_credentials(tmp_path):
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(403)))
    with patch("video_analysis.media.ensure_public_url"):
        with pytest.raises(MediaError, match="could not be downloaded"):
            download_public_video("https://example.com/clip.mp4?signature=QUERY_SECRET", tmp_path / "clip.mp4", client=client)
    assert "QUERY_SECRET" not in provenance_url("https://example.com/clip.mp4?signature=QUERY_SECRET")
    assert not (tmp_path / "clip.mp4").exists()


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg required")
def test_real_media_compression_hash_and_contiguous_chunking(tmp_path):
    source = tmp_path / "source with spaces.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=720x1280:rate=30",
                    "-f", "lavfi", "-i", "sine=frequency=440", "-t", "3.34", "-c:v", "libx264", "-preset", "ultrafast", str(source)], check=True)
    full = prepare_video(source, tmp_path / "full")
    derivative = full.segments[0].path
    details = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(derivative)]))
    assert len(details["streams"]) == 1
    assert details["streams"][0]["width"] == 640 and details["streams"][0]["r_frame_rate"] == "10/1"
    assert data_url_size(derivative) == len(as_data_url(derivative))
    with patch("video_analysis.media.compress", side_effect=AssertionError("must use cache")):
        assert prepare_video(source, tmp_path / "full") == full
    limit = int(data_url_size(derivative) * .65)
    chunks = prepare_video(source, tmp_path / "chunks", max_data_url_bytes=limit)
    assert len(chunks.segments) > 1
    cursor = 0.0
    for segment in chunks.segments:
        assert segment.start_seconds == pytest.approx(cursor)
        cursor += segment.source_duration_seconds
        assert data_url_size(segment.path) <= limit
    assert cursor == pytest.approx(full.duration_seconds)
    assert sha256_file(source) == full.sha256


def test_agent_decisions_preserved_rendered_but_never_remote_confirmed(tmp_path):
    from test_arcane_forge_cli import arcane_forge as af
    local = af.default_project_context("7")
    local["agent_decisions"] = [{"decision": "Use rotating gates", "review_status": "pending_human_review"}]
    incoming = af.default_project_context("7")
    incoming["design_decisions"] = [{"decision": "Portrait layout confirmed by user"}]
    merged = af.merge_project_context(local, incoming)
    af.save_project_context(tmp_path, merged)
    saved = af.load_project_context(tmp_path)["agent_decisions"][0]
    assert saved["decision"] == "Use rotating gates" and saved["review_status"] == "pending_human_review"
    entries, skipped = af.local_context_entries_for_remote(merged)
    assert "Use rotating gates" not in json.dumps(entries)
    assert any(item["local_bucket"] == "agent_decisions" for item in skipped)
    rendered = af.render_design_memory(merged)
    assert rendered.index("Use rotating gates") > rendered.index("Agent-Selected")
    assert (tmp_path / "docs/design_memory.html").exists()
    assert af.summarize_project_context_diff(merged, [])["local_only_agent_decisions"] == merged["agent_decisions"]
    assert af.merge_project_context(local, {"project_id": "7"}, replace=True)["agent_decisions"] == local["agent_decisions"]
    assert af.merge_project_context(local, {"agent_decisions": []}, replace=True)["agent_decisions"] == []


@pytest.mark.parametrize("command", [["pull", "--replace"], ["apply-plan", "--json", '{"operations":[]}']])
def test_remote_refresh_preserves_pending_local_agent_decisions(tmp_path, command, capsys):
    from test_arcane_forge_cli import arcane_forge as af
    local = af.default_project_context("7")
    local["agent_decisions"] = [{"decision": "Rotating gates", "source": "agent_delegated"}]
    af.save_project_context(tmp_path, local)
    response = {"items": [], "next_cursor": None, "project_memory_version": 1}
    with patch.object(af, "api_request_v2", return_value=response) as api:
        assert af.main(["--workspace", str(tmp_path), "context", *command, "--project-id", "7"]) == 0
    assert af.load_project_context(tmp_path)["agent_decisions"][0]["decision"] == "Rotating gates"
    assert all(call.args[1] == "GET" for call in api.call_args_list)


def test_untracked_remote_doc_collision_does_not_upload(tmp_path, capsys):
    from test_arcane_forge_cli import arcane_forge as af
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/gdd.md").write_text("# Local working design\n")
    remote = {"id": "remote-existing", "document_name": "gdd.md", "status": "completed"}
    with patch.object(af, "list_remote_kb_entries", return_value=[remote]), patch.object(af, "upload_kb_doc") as upload:
        af.main(["--workspace", str(tmp_path), "docs", "push", "--project-id", "7"])
    upload.assert_not_called()
    assert json.loads(capsys.readouterr().out)["skipped_conflicts"] == ["gdd.md"]


def test_docs_sync_rejects_symlinks_before_read_or_write(tmp_path, capsys):
    from test_arcane_forge_cli import arcane_forge as af
    (tmp_path / "docs").mkdir()
    secret = tmp_path / "private.env"
    secret.write_text("DO_NOT_UPLOAD_OR_OVERWRITE")
    (tmp_path / "docs/gdd.md").symlink_to(secret)
    with pytest.raises(af.ArcaneForgeError, match="Symlinked"):
        af.scan_local_docs(tmp_path)
    with pytest.raises(af.ArcaneForgeError, match="Symlinked"):
        af.docs_text(tmp_path, "docs")
    remote = {"id": "remote-existing", "document_name": "gdd.md", "status": "completed", "has_storage": True}
    with patch.object(af, "list_remote_kb_entries", return_value=[remote]), patch.object(af, "download_bytes_for_url") as download:
        assert af.main(["--workspace", str(tmp_path), "docs", "pull", "--project-id", "7", "--force"]) == 1
    download.assert_not_called()
    assert secret.read_text() == "DO_NOT_UPLOAD_OR_OVERWRITE"


def test_blank_credentials_are_ignored_private_and_not_overwritten(tmp_path, capsys):
    from test_arcane_forge_cli import arcane_forge as af
    args = ["--workspace", str(tmp_path), "config", "init", "--credentials-file"]
    assert af.main(args) == 0
    key_file = tmp_path / ".arcane-forge/agent.env"
    key_file.write_text("ARK_API_KEY=DO_NOT_PRINT_SENTINEL\n")
    assert af.main(args) == 0
    assert "DO_NOT_PRINT_SENTINEL" in key_file.read_text()
    assert "DO_NOT_PRINT_SENTINEL" not in capsys.readouterr().out
    assert ".arcane-forge/agent.env" in (tmp_path / ".gitignore").read_text()
    if os.name == "posix":
        assert key_file.stat().st_mode & 0o777 == 0o600
