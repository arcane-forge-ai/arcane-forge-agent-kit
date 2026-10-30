import io
import base64
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import importlib.util


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "arcane_forge.py"
SPEC = importlib.util.spec_from_file_location("arcane_forge", SCRIPT)
arcane_forge = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules["arcane_forge"] = arcane_forge
SPEC.loader.exec_module(arcane_forge)


class ArcaneForgeCliTest(unittest.TestCase):
    def run_cli(self, workspace: Path, *args: str) -> tuple[int, str]:
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            code = arcane_forge.main(["--workspace", str(workspace), *args])
        return code, stdout.getvalue()

    def write_png(self, workspace: Path, name: str = "image.png") -> Path:
        path = workspace / name
        path.write_bytes(
            base64.b64decode(
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl2ZQAAAABJRU5ErkJggg=="
            )
        )
        return path

    def test_config_init_writes_example(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            code, output = self.run_cli(workspace, "config", "init")
            self.assertEqual(code, 0)
            example = workspace / ".arcane-forge" / "agent.env.example"
            self.assertTrue(example.exists())
            text = example.read_text(encoding="utf-8")
            self.assertIn("ARCANE_FORGE_API_BASE_URL=https://arcane-forge-service.dev.arcaneforge.ai/", text)
            self.assertIn("SUPABASE_EMAIL=", text)
            self.assertIn(str(example), output)

    def test_config_init_accepts_command_workspace_arg(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                code = arcane_forge.main(["config", "init", "--workspace", str(workspace)])
            self.assertEqual(code, 0)
            self.assertTrue((workspace / ".arcane-forge" / "agent.env.example").exists())

    def test_auth_login_stores_tokens_without_password(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            env_file = workspace / ".arcane-forge" / "agent.env"
            env_file.parent.mkdir(parents=True)
            env_file.write_text(
                "SUPABASE_URL=https://example.supabase.co\nSUPABASE_ANON_KEY=anon\n",
                encoding="utf-8",
            )
            response = {
                "access_token": "access",
                "refresh_token": "refresh",
                "expires_in": 3600,
                "token_type": "bearer",
                "user": {"id": "user-1"},
            }
            with patch.object(arcane_forge, "request_json", return_value=response), patch(
                "sys.stdin", io.StringIO("secret\n")
            ):
                code, _ = self.run_cli(
                    workspace,
                    "auth",
                    "login",
                    "--email",
                    "user@example.com",
                    "--password-stdin",
                )
            self.assertEqual(code, 0)
            auth = json.loads((workspace / ".arcane-forge" / "auth.json").read_text(encoding="utf-8"))
            self.assertEqual(auth["access_token"], "access")
            self.assertEqual(auth["refresh_token"], "refresh")
            self.assertEqual(auth["email"], "user@example.com")
            self.assertNotIn("password", auth)

    def test_project_ensure_reuses_existing_project(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            auth_dir = workspace / ".arcane-forge"
            auth_dir.mkdir()
            (auth_dir / "auth.json").write_text(json.dumps({"access_token": "token"}), encoding="utf-8")
            existing = [{"id": 7, "name": "Existing", "description": "Old"}]
            with patch.object(arcane_forge, "api_request", return_value=existing) as api_request:
                code, output = self.run_cli(
                    workspace,
                    "project",
                    "ensure",
                    "--name",
                    "Existing",
                    "--description",
                    "New",
                )
            self.assertEqual(code, 0)
            self.assertEqual(api_request.call_count, 1)
            self.assertEqual(json.loads(output)["id"], 7)

    def test_poll_returns_failure_code_for_failed_generation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch.object(
                arcane_forge,
                "fetch_generation",
                return_value={"id": "gen-1", "status": "failed", "error_message": "bad prompt"},
            ):
                code, output = self.run_cli(
                    workspace,
                    "image",
                    "poll",
                    "--generation-id",
                    "gen-1",
                    "--timeout",
                    "1",
                )
            self.assertEqual(code, 2)
            self.assertEqual(json.loads(output)["status"], "failed")

    def test_image_generate_defaults_to_three_candidates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            responses = [
                {"id": "gen-1", "status": "queued"},
                {"id": "gen-2", "status": "queued"},
                {"id": "gen-3", "status": "queued"},
            ]
            with patch.object(arcane_forge, "api_request", side_effect=responses) as api_request:
                code, output = self.run_cli(
                    workspace,
                    "image",
                    "generate",
                    "--asset-id",
                    "asset-1",
                    "--prompt",
                    "test prompt",
                )
            self.assertEqual(code, 0)
            self.assertEqual(api_request.call_count, 3)
            data = json.loads(output)
            self.assertEqual(data["count"], 3)
            self.assertEqual([item["id"] for item in data["generations"]], ["gen-1", "gen-2", "gen-3"])

    def test_image_generate_count_one_keeps_single_response_shape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch.object(
                arcane_forge,
                "api_request",
                return_value={"id": "gen-1", "status": "queued"},
            ) as api_request:
                code, output = self.run_cli(
                    workspace,
                    "image",
                    "generate",
                    "--asset-id",
                    "asset-1",
                    "--prompt",
                    "test prompt",
                    "--count",
                    "1",
                )
            self.assertEqual(code, 0)
            self.assertEqual(api_request.call_count, 1)
            self.assertEqual(json.loads(output)["id"], "gen-1")

    def test_download_writes_file_and_updates_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            docs = workspace / "docs"
            docs.mkdir()
            (docs / "asset_manifest.json").write_text(
                json.dumps({"version": 1, "assets": [{"id": "player", "kind": "image"}]}),
                encoding="utf-8",
            )
            with patch.object(
                arcane_forge,
                "fetch_generation",
                return_value={"id": "gen-1", "status": "completed", "image_url": "https://cdn.example/player.png"},
            ), patch.object(
                arcane_forge,
                "request_bytes",
                return_value=(200, {"Content-Type": "image/png"}, b"png-bytes"),
            ):
                code, output = self.run_cli(
                    workspace,
                    "image",
                    "download",
                    "--generation-id",
                    "gen-1",
                    "--manifest-id",
                    "player",
                )
            self.assertEqual(code, 0)
            result = json.loads(output)
            self.assertTrue(Path(result["output"]).exists())
            manifest = json.loads((docs / "asset_manifest.json").read_text(encoding="utf-8"))
            player = manifest["assets"][0]
            self.assertEqual(player["backend_generation_id"], "gen-1")
            self.assertEqual(player["integration_status"], "downloaded")

    def test_context_import_merges_and_closes_answered_question(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            first = {
                "project_id": "42",
                "open_questions": [
                    {"question": "Should combat be turn-based?", "priority": "high"}
                ],
            }
            code, _ = self.run_cli(workspace, "context", "import", "--json", json.dumps(first))
            self.assertEqual(code, 0)

            second = {"design_decisions": ["Use turn-based combat."]}
            code, output = self.run_cli(workspace, "context", "import", "--json", json.dumps(second))
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(output)["counts"]["open_questions"], 0)

            context_path = workspace / ".arcane-forge" / "project-context.json"
            memory_path = workspace / "docs" / "design_memory.md"
            context = json.loads(context_path.read_text(encoding="utf-8"))
            self.assertEqual(context["project_id"], "42")
            self.assertEqual(context["open_questions"], [])
            self.assertEqual(context["design_decisions"][0]["decision"], "Use turn-based combat.")
            self.assertIn("Use turn-based combat.", memory_path.read_text(encoding="utf-8"))

    def test_docs_status_uses_v1_kb_files_and_file_id_conflicts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            docs = workspace / "docs"
            config = workspace / ".arcane-forge"
            docs.mkdir()
            config.mkdir()
            (docs / "gdd.md").write_text("# GDD\n\nNew local content\n", encoding="utf-8")
            old_hash = arcane_forge.sha256_bytes(b"# GDD\n\nOld synced content\n")
            (config / "sync-manifest.json").write_text(
                json.dumps(
                    {
                        "version": 1,
                        "project_id": "7",
                        "docs": {
                            "gdd.md": {
                                "file_path": "gdd.md",
                                "document_name": "gdd.md",
                                "remote_file_id": 2,
                                "last_pulled_hash": old_hash,
                                "last_uploaded_hash": old_hash,
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            remote_files = {
                "files": [
                    {
                        "id": 1,
                        "document_name": "gdd.md",
                        "entry_type": "link",
                        "created_at": "2026-01-01T00:00:00Z",
                    },
                    {
                        "id": 2,
                        "document_name": "gdd.md",
                        "entry_type": "document",
                        "authority_level": "deprecated",
                        "has_storage": True,
                        "status": "completed",
                        "created_at": "2026-01-01T00:00:00Z",
                    },
                    {
                        "id": 3,
                        "document_name": "gdd.md",
                        "entry_type": "document",
                        "authority_level": "reference",
                        "has_storage": True,
                        "status": "completed",
                        "created_at": "2026-01-02T00:00:00Z",
                    },
                    {
                        "id": 4,
                        "document_name": "lore.md",
                        "entry_type": "document",
                        "has_storage": False,
                        "status": "processing",
                        "created_at": "2026-01-03T00:00:00Z",
                    },
                ]
            }
            with patch.object(arcane_forge, "api_request", return_value=remote_files) as api_request, patch.object(
                arcane_forge, "api_request_v2"
            ) as api_request_v2:
                code, output = self.run_cli(workspace, "docs", "status", "--project-id", "7")
            self.assertEqual(code, 0)
            status = json.loads(output)
            self.assertEqual(status["counts"]["needs_review"], 1)
            self.assertEqual(status["examples"]["needs_review"], ["gdd.md"])
            self.assertEqual(status["counts"]["online_not_ready"], 1)
            self.assertEqual(status["examples"]["online_not_ready"], ["lore.md"])
            api_request.assert_called_once_with(unittest.mock.ANY, "GET", "/projects/7/files")
            api_request_v2.assert_not_called()

    def test_docs_push_uploads_new_and_changed_docs_to_same_v1_endpoint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            docs = workspace / "docs"
            config = workspace / ".arcane-forge"
            docs.mkdir()
            config.mkdir()
            (config / "auth.json").write_text(json.dumps({"access_token": "token"}), encoding="utf-8")
            (docs / "gdd.md").write_text("# GDD\n\nChanged local content\n", encoding="utf-8")
            (docs / "lore.md").write_text("# Lore\n\nNew local content\n", encoding="utf-8")
            old_hash = arcane_forge.sha256_bytes(b"# GDD\n\nOld synced content\n")
            (config / "sync-manifest.json").write_text(
                json.dumps(
                    {
                        "version": 1,
                        "project_id": "7",
                        "docs": {
                            "gdd.md": {
                                "file_path": "gdd.md",
                                "document_name": "gdd.md",
                                "remote_file_id": 10,
                                "last_uploaded_hash": old_hash,
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            remote_before = {
                "files": [
                    {
                        "id": 10,
                        "document_name": "gdd.md",
                        "entry_type": "document",
                        "authority_level": "reference",
                        "has_storage": True,
                        "status": "completed",
                        "created_at": "2026-01-01T00:00:00Z",
                    }
                ]
            }
            remote_after = {
                "files": [
                    {
                        "id": 11,
                        "document_name": "gdd.md",
                        "entry_type": "document",
                        "authority_level": "reference",
                        "has_storage": True,
                        "status": "completed",
                        "created_at": "2026-01-02T00:00:00Z",
                    },
                    {
                        "id": 12,
                        "document_name": "lore.md",
                        "entry_type": "document",
                        "authority_level": "reference",
                        "has_storage": True,
                        "status": "completed",
                        "created_at": "2026-01-02T00:00:01Z",
                    },
                ]
            }
            with patch.object(arcane_forge, "api_request", side_effect=[remote_before, remote_after]), patch.object(
                arcane_forge,
                "request_bytes",
                return_value=(200, {}, b'{"ok":true}'),
            ) as request_bytes, patch.object(arcane_forge, "api_request_v2") as api_request_v2:
                code, output = self.run_cli(
                    workspace,
                    "docs",
                    "push",
                    "--project-id",
                    "7",
                    "--comment",
                    "not sent to v1 upload",
                )
            self.assertEqual(code, 0)
            result = json.loads(output)
            self.assertEqual(result["pushed"], ["gdd.md", "lore.md"])
            self.assertEqual(request_bytes.call_count, 2)
            for call in request_bytes.call_args_list:
                self.assertEqual(call.args[0], "POST")
                self.assertEqual(call.args[1], "https://arcane-forge-service.dev.arcaneforge.ai/api/v1/projects/7/files")
                self.assertIn("multipart/form-data", call.kwargs["headers"]["Content-Type"])
                self.assertIn(b'Content-Disposition: form-data; name="file"; filename="', call.kwargs["body"])
                self.assertIn(b'Content-Disposition: form-data; name="filename"', call.kwargs["body"])
                self.assertNotIn(b"not sent to v1 upload", call.kwargs["body"])
            manifest = json.loads((config / "sync-manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["docs"]["gdd.md"]["remote_file_id"], 11)
            self.assertEqual(manifest["docs"]["lore.md"]["remote_file_id"], 12)
            self.assertNotIn("remote_version", manifest["docs"]["gdd.md"])
            api_request_v2.assert_not_called()

    def test_docs_push_skips_conflict_when_active_remote_file_id_changed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            docs = workspace / "docs"
            config = workspace / ".arcane-forge"
            docs.mkdir()
            config.mkdir()
            (config / "auth.json").write_text(json.dumps({"access_token": "token"}), encoding="utf-8")
            (docs / "gdd.md").write_text("# GDD\n\nChanged local content\n", encoding="utf-8")
            old_hash = arcane_forge.sha256_bytes(b"# GDD\n\nOld synced content\n")
            (config / "sync-manifest.json").write_text(
                json.dumps(
                    {
                        "version": 1,
                        "project_id": "7",
                        "docs": {
                            "gdd.md": {
                                "file_path": "gdd.md",
                                "document_name": "gdd.md",
                                "remote_file_id": 10,
                                "last_uploaded_hash": old_hash,
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            remote_before = {
                "files": [
                    {
                        "id": 11,
                        "document_name": "gdd.md",
                        "entry_type": "document",
                        "authority_level": "reference",
                        "has_storage": True,
                        "status": "completed",
                        "created_at": "2026-01-02T00:00:00Z",
                    }
                ]
            }
            with patch.object(arcane_forge, "api_request", return_value=remote_before) as api_request, patch.object(
                arcane_forge, "request_bytes"
            ) as request_bytes, patch.object(arcane_forge, "api_request_v2") as api_request_v2:
                code, output = self.run_cli(workspace, "docs", "push", "--project-id", "7")
            self.assertEqual(code, 0)
            result = json.loads(output)
            self.assertEqual(result["pushed"], [])
            self.assertEqual(result["skipped_conflicts"], ["gdd.md"])
            api_request.assert_called_once_with(unittest.mock.ANY, "GET", "/projects/7/files")
            request_bytes.assert_not_called()
            api_request_v2.assert_not_called()

    def test_docs_pull_downloads_active_kb_doc_from_signed_url(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            remote_files = {
                "files": [
                    {
                        "id": 21,
                        "document_name": "gdd.md",
                        "entry_type": "document",
                        "authority_level": "reference",
                        "has_storage": True,
                        "status": "completed",
                        "created_at": "2026-01-02T00:00:00Z",
                    }
                ]
            }
            with patch.object(
                arcane_forge,
                "api_request",
                side_effect=[remote_files, {"download_url": "https://signed.example/gdd.md"}],
            ) as api_request, patch.object(
                arcane_forge,
                "request_bytes",
                return_value=(200, {"Content-Type": "text/markdown"}, b"# GDD\n\nRemote content\n"),
            ) as request_bytes, patch.object(arcane_forge, "api_request_v2") as api_request_v2:
                code, output = self.run_cli(workspace, "docs", "pull", "--project-id", "7")
            self.assertEqual(code, 0)
            result = json.loads(output)
            self.assertEqual(result["pulled"], ["gdd.md"])
            self.assertEqual((workspace / "docs" / "gdd.md").read_text(encoding="utf-8"), "# GDD\n\nRemote content\n")
            self.assertEqual(api_request.call_args_list[0].args[2], "/projects/7/files")
            self.assertEqual(api_request.call_args_list[1].args[2], "/projects/7/files/21/download")
            request_bytes.assert_called_once_with("GET", "https://signed.example/gdd.md")
            manifest = json.loads((workspace / ".arcane-forge" / "sync-manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["docs"]["gdd.md"]["remote_file_id"], 21)
            self.assertEqual(manifest["docs"]["gdd.md"]["last_pulled_hash"], arcane_forge.hash_file(workspace / "docs" / "gdd.md"))
            api_request_v2.assert_not_called()

    def test_context_status_remote_uses_project_context_endpoint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            remote = {
                "items": [
                    {"id": "mem_1", "type": "decision", "content": "Use local two-player first."},
                    {"id": "mem_2", "type": "preference", "content": "Keep chess legible."},
                ],
                "next_cursor": None,
                "project_memory_version": 4,
            }
            with patch.object(arcane_forge, "api_request_v2", return_value=remote) as api_request:
                code, output = self.run_cli(workspace, "context", "status", "--project-id", "7", "--remote")
            self.assertEqual(code, 0)
            result = json.loads(output)
            self.assertEqual(result["remote_sync"]["status"], "reachable")
            self.assertEqual(result["remote_sync"]["remote_count"], 2)
            self.assertEqual(result["remote_sync"]["remote_counts_by_type"]["decision"], 1)
            api_request.assert_called_once()
            self.assertIn("/projects/7/project-context", api_request.call_args.args[2])

    def test_context_pull_merges_remote_project_context_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            remote = {
                "items": [
                    {
                        "id": "mem_1",
                        "type": "decision",
                        "content": "Use local two-player first.",
                        "status": "confirmed",
                    },
                    {
                        "id": "mem_2",
                        "type": "domain_concept",
                        "content": "The merchant creates gold timing pressure.",
                        "status": "confirmed",
                    },
                ],
                "next_cursor": None,
                "project_memory_version": 5,
            }
            with patch.object(arcane_forge, "api_request_v2", return_value=remote):
                code, output = self.run_cli(workspace, "context", "pull", "--project-id", "7")
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(output)["pulled"], 2)
            context = json.loads((workspace / ".arcane-forge" / "project-context.json").read_text(encoding="utf-8"))
            self.assertEqual(context["design_decisions"][0]["decision"], "Use local two-player first.")
            self.assertEqual(context["established_facts"][0]["fact"], "The merchant creates gold timing pressure.")
            manifest = json.loads((workspace / ".arcane-forge" / "sync-manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["context"]["project_memory_version"], 5)
            self.assertIn("mem_1", manifest["context"]["remote_entry_ids"])

    def test_context_push_creates_missing_entries_and_skips_open_questions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            arcane_forge.save_project_context(
                workspace,
                arcane_forge.merge_project_context(
                    arcane_forge.default_project_context("7"),
                    {
                        "design_decisions": ["Use local two-player first."],
                        "open_questions": [{"question": "Should the merchant move every turn?", "priority": "high"}],
                    },
                ),
            )
            created = {
                "id": "mem_1",
                "type": "decision",
                "content": "Use local two-player first.",
                "status": "confirmed",
            }
            responses = [
                {"items": [], "next_cursor": None, "project_memory_version": 0},
                created,
                {"items": [created], "next_cursor": None, "project_memory_version": 1},
            ]
            with patch.object(arcane_forge, "api_request_v2", side_effect=responses) as api_request:
                code, output = self.run_cli(workspace, "context", "push", "--project-id", "7")
            self.assertEqual(code, 0)
            result = json.loads(output)
            self.assertEqual(result["created"][0]["id"], "mem_1")
            self.assertEqual(result["skipped_unsupported"][0]["local_bucket"], "open_questions")
            self.assertEqual(api_request.call_args_list[1].args[1], "POST")
            self.assertEqual(api_request.call_args_list[1].args[2], "/projects/7/project-context")

    def test_context_extract_session_calls_extract_endpoint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch.object(
                arcane_forge,
                "api_request_v2",
                return_value={"pending_count": 2, "items": [{"id": "pending-1"}]},
            ) as api_request:
                code, output = self.run_cli(workspace, "context", "extract-session", "--session-id", "sess-1")
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(output)["pending_count"], 2)
            api_request.assert_called_once_with(
                unittest.mock.ANY,
                "POST",
                "/sessions/sess-1/knowledge/extract",
            )

    def test_context_session_get_and_update_use_session_context_endpoint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch.object(
                arcane_forge,
                "api_request_v2",
                return_value={"open_questions": [{"question": "What is the target mode?"}]},
            ) as api_request:
                code, output = self.run_cli(workspace, "context", "session-get", "--session-id", "sess-1")
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(output)["open_questions"][0]["question"], "What is the target mode?")
            api_request.assert_called_once_with(unittest.mock.ANY, "GET", "/sessions/sess-1/context")

            with patch.object(arcane_forge, "api_request_v2", return_value={"success": True}) as api_request:
                code, _ = self.run_cli(
                    workspace,
                    "context",
                    "session-update",
                    "--session-id",
                    "sess-1",
                    "--key",
                    "open_questions",
                    "--value-json",
                    '[{"question":"Which board size?","priority":"high"}]',
                )
            self.assertEqual(code, 0)
            api_request.assert_called_once_with(
                unittest.mock.ANY,
                "PATCH",
                "/sessions/sess-1/context",
                {"key": "open_questions", "value": [{"question": "Which board size?", "priority": "high"}]},
            )

    def test_context_session_close_question_uses_remove_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch.object(arcane_forge, "api_request_v2", return_value={"success": True}) as api_request:
                code, _ = self.run_cli(
                    workspace,
                    "context",
                    "session-close-question",
                    "--session-id",
                    "sess-1",
                    "--question",
                    "Which board size?",
                )
            self.assertEqual(code, 0)
            api_request.assert_called_once_with(
                unittest.mock.ANY,
                "PATCH",
                "/sessions/sess-1/context",
                {"key": "open_questions_remove", "value": {"question": "Which board size?"}},
            )

    def test_context_session_pull_merges_open_questions_into_local_memory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            session_context = {
                "established_facts": [{"fact": "Board starts as normal chess."}],
                "design_decisions": [{"decision": "Use gold as tempo."}],
                "user_preferences": ["Keep the design readable."],
                "open_questions": [{"question": "Should bribes transfer gold?", "priority": "medium"}],
            }
            with patch.object(arcane_forge, "api_request_v2", return_value=session_context):
                code, output = self.run_cli(
                    workspace,
                    "context",
                    "session-pull",
                    "--session-id",
                    "sess-1",
                    "--project-id",
                    "7",
                )
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(output)["counts"]["open_questions"], 1)
            context = json.loads((workspace / ".arcane-forge" / "project-context.json").read_text(encoding="utf-8"))
            self.assertEqual(context["open_questions"][0]["question"], "Should bribes transfer gold?")
            self.assertIn("Should bribes transfer gold?", (workspace / "docs" / "design_memory.md").read_text(encoding="utf-8"))

    def test_context_diff_reports_local_remote_and_open_question_buckets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            arcane_forge.save_project_context(
                workspace,
                arcane_forge.merge_project_context(
                    arcane_forge.default_project_context("7"),
                    {
                        "design_decisions": ["Use local two-player first."],
                        "open_questions": [{"question": "Should the merchant move every turn?", "priority": "high"}],
                    },
                ),
            )
            remote = {
                "items": [{"id": "mem_1", "type": "preference", "content": "Keep chess legible."}],
                "next_cursor": None,
                "project_memory_version": 2,
            }
            with patch.object(arcane_forge, "api_request_v2", return_value=remote):
                code, output = self.run_cli(workspace, "context", "diff", "--project-id", "7")
            self.assertEqual(code, 0)
            diff = json.loads(output)
            self.assertEqual(diff["counts"]["local_only"], 1)
            self.assertEqual(diff["counts"]["remote_only"], 1)
            self.assertEqual(diff["counts"]["local_only_open_questions"], 1)

    def test_context_apply_plan_requires_allow_delete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            plan = {"operations": [{"op": "delete", "entry_id": "mem_1"}]}
            with patch.object(arcane_forge, "api_request_v2") as api_request:
                code, _ = self.run_cli(workspace, "context", "apply-plan", "--project-id", "7", "--json", json.dumps(plan))
            self.assertEqual(code, 1)
            api_request.assert_not_called()

    def test_context_apply_plan_applies_crud_and_refreshes_local_memory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            arcane_forge.save_project_context(
                workspace,
                arcane_forge.merge_project_context(
                    arcane_forge.default_project_context("7"),
                    {
                        "design_decisions": ["Old local decision to be removed."],
                        "open_questions": [{"question": "Should the merchant move every turn?", "priority": "high"}],
                    },
                ),
            )
            plan = {
                "operations": [
                    {"op": "create", "type": "decision", "content": "Use local two-player first."},
                    {"op": "update", "entry_id": "mem_old", "content": "Keep chess rules legible."},
                    {"op": "delete", "entry_id": "mem_delete"},
                ]
            }
            refreshed = {
                "items": [
                    {"id": "mem_new", "type": "decision", "content": "Use local two-player first."},
                    {"id": "mem_old", "type": "preference", "content": "Keep chess rules legible."},
                ],
                "next_cursor": None,
                "project_memory_version": 9,
            }
            responses = [
                {"id": "mem_new", "type": "decision", "content": "Use local two-player first."},
                {"id": "mem_old", "type": "preference", "content": "Keep chess rules legible."},
                {"success": True, "entry_id": "mem_delete"},
                refreshed,
            ]
            with patch.object(arcane_forge, "api_request_v2", side_effect=responses) as api_request:
                code, output = self.run_cli(
                    workspace,
                    "context",
                    "apply-plan",
                    "--project-id",
                    "7",
                    "--json",
                    json.dumps(plan),
                    "--allow-delete",
                )
            self.assertEqual(code, 0)
            result = json.loads(output)
            self.assertTrue(result["local_refreshed"])
            self.assertEqual(len(result["applied"]), 3)
            self.assertEqual(api_request.call_args_list[0].args[1], "POST")
            self.assertEqual(api_request.call_args_list[1].args[1], "PATCH")
            self.assertEqual(api_request.call_args_list[2].args[1], "DELETE")
            context = json.loads((workspace / ".arcane-forge" / "project-context.json").read_text(encoding="utf-8"))
            self.assertEqual(context["design_decisions"][0]["decision"], "Use local two-player first.")
            self.assertEqual(context["user_preferences"][0]["preference"], "Keep chess rules legible.")
            self.assertEqual(context["open_questions"][0]["question"], "Should the merchant move every turn?")
            self.assertNotIn("Old local decision to be removed.", json.dumps(context))

    def test_image_upload_existing_asset_registers_then_uploads_and_preserves_inline_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            image = self.write_png(workspace)
            asset = {"id": "asset-1", "project_id": 7, "name": "Hero"}
            registered = {
                "id": "gen-1",
                "asset_id": "asset-1",
                "status": "pending",
                "metadata": {"provenance": {"origin": "external_generated"}},
            }
            completed = {
                **registered,
                "status": "completed",
                "image_url": "https://cdn.example/hero.png",
                "metadata": {"provenance": {"origin": "external_generated", "sha256": "server-hash"}},
            }
            with patch.object(arcane_forge, "fetch_image_asset", return_value=asset), patch.object(
                arcane_forge, "register_external_image", return_value=registered
            ) as register, patch.object(
                arcane_forge,
                "upload_registered_image",
                return_value={"image_url": "https://cdn.example/hero.png"},
            ) as upload, patch.object(arcane_forge, "fetch_generation", return_value=completed):
                code, output = self.run_cli(
                    workspace,
                    "image",
                    "upload",
                    "--asset-id",
                    "asset-1",
                    "--project-id",
                    "7",
                    "--file",
                    str(image),
                    "--prompt",
                    "A hand-painted hero portrait",
                    "--provider",
                    "openai",
                    "--model",
                    "gpt-image-1",
                )
            self.assertEqual(code, 0)
            result = json.loads(output)
            self.assertEqual(result["project"]["id"], "7")
            self.assertEqual(result["asset"]["id"], "asset-1")
            self.assertEqual(result["generation"]["id"], "gen-1")
            self.assertEqual(result["public_url"], "https://cdn.example/hero.png")
            self.assertTrue(Path(result["prompt_copy"]).is_file())
            self.assertEqual(register.call_args.kwargs["prompt"], "A hand-painted hero portrait")
            upload.assert_called_once()

    def test_image_upload_create_asset_mode_reuses_exact_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            image = self.write_png(workspace)
            asset = {"id": "asset-reused", "project_id": 9, "name": "Board"}
            with patch.object(
                arcane_forge, "find_or_create_image_asset", return_value=(asset, False)
            ) as find_asset, patch.object(
                arcane_forge,
                "register_external_image",
                return_value={"id": "gen-board", "asset_id": "asset-reused", "metadata": {}},
            ), patch.object(
                arcane_forge,
                "upload_registered_image",
                return_value={"image_url": "https://cdn.example/board.png"},
            ), patch.object(
                arcane_forge,
                "fetch_generation",
                return_value={"id": "gen-board", "asset_id": "asset-reused", "status": "completed", "metadata": {}},
            ):
                code, output = self.run_cli(
                    workspace,
                    "image",
                    "upload",
                    "--name",
                    "Board",
                    "--project-id",
                    "9",
                    "--description",
                    "Main board",
                    "--tag",
                    "environment",
                    "--file",
                    str(image),
                    "--origin",
                    "user_authored",
                )
            self.assertEqual(code, 0)
            self.assertFalse(json.loads(output)["asset_created"])
            self.assertEqual(find_asset.call_args.kwargs["tags"], ["environment"])

    def test_image_upload_failure_returns_generation_and_retry_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            image = self.write_png(workspace)
            with patch.object(
                arcane_forge,
                "fetch_image_asset",
                return_value={"id": "asset-1", "project_id": 7},
            ), patch.object(
                arcane_forge,
                "register_external_image",
                return_value={"id": "gen-retry", "asset_id": "asset-1"},
            ), patch.object(
                arcane_forge, "upload_registered_image", side_effect=arcane_forge.ArcaneForgeError("offline")
            ):
                code, output = self.run_cli(
                    workspace,
                    "image",
                    "upload",
                    "--asset-id",
                    "asset-1",
                    "--file",
                    str(image),
                )
            self.assertEqual(code, 2)
            result = json.loads(output)
            self.assertEqual(result["generation_id"], "gen-retry")
            self.assertIn("--generation-id gen-retry", result["retry_command"])

    def test_image_upload_generation_mode_reuses_registration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            image = self.write_png(workspace)
            pending = {"id": "gen-existing", "asset_id": "asset-1", "status": "failed", "metadata": {}}
            completed = {
                "id": "gen-existing",
                "asset_id": "asset-1",
                "status": "completed",
                "image_url": "https://cdn.example/retry.png",
                "metadata": {"provenance": {}},
            }
            with patch.object(arcane_forge, "fetch_generation", side_effect=[pending, completed]), patch.object(
                arcane_forge,
                "fetch_image_asset",
                return_value={"id": "asset-1", "project_id": 7},
            ), patch.object(arcane_forge, "register_external_image") as register, patch.object(
                arcane_forge,
                "upload_registered_image",
                return_value={"image_url": "https://cdn.example/retry.png"},
            ) as upload:
                code, output = self.run_cli(
                    workspace,
                    "image",
                    "upload",
                    "--generation-id",
                    "gen-existing",
                    "--project-id",
                    "7",
                    "--file",
                    str(image),
                )
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(output)["generation_id"], "gen-existing")
            register.assert_not_called()
            self.assertEqual(upload.call_args.args[1], "gen-existing")

    def test_upload_manifest_dry_run_is_mutation_free(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            image = self.write_png(workspace)
            manifest = workspace / "import.json"
            manifest.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "project_id": "7",
                        "assets": [
                            {
                                "key": "hero",
                                "name": "Hero",
                                "images": [{"key": "v1", "file": image.name, "origin": "external_generated"}],
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            with patch.object(arcane_forge, "api_request", return_value={"assets": []}) as api_request, patch.object(
                arcane_forge, "find_or_create_image_asset"
            ) as create_asset, patch.object(arcane_forge, "register_external_image") as register, patch.object(
                arcane_forge, "upload_registered_image"
            ) as upload:
                code, output = self.run_cli(
                    workspace, "image", "upload-manifest", "--input", str(manifest), "--dry-run"
                )
            self.assertEqual(code, 0)
            self.assertTrue(json.loads(output)["dry_run"])
            self.assertEqual(api_request.call_args.args[1], "GET")
            create_asset.assert_not_called()
            register.assert_not_called()
            upload.assert_not_called()

    def test_upload_manifest_ledger_resume_reuses_failed_generation_and_rejects_changed_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            image = self.write_png(workspace)
            manifest = workspace / "import.json"
            manifest.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "project_id": "7",
                        "assets": [
                            {
                                "key": "hero",
                                "name": "Hero",
                                "images": [{"key": "v1", "file": image.name, "origin": "external_generated", "prompt": "Hero"}],
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            first_ledger = workspace / "first.jsonl"
            asset = {"id": "asset-1", "project_id": 7, "name": "Hero"}
            with patch.object(arcane_forge, "api_request", return_value={"assets": []}), patch.object(
                arcane_forge, "find_or_create_image_asset", return_value=(asset, True)
            ), patch.object(
                arcane_forge,
                "register_external_image",
                return_value={"id": "gen-1", "asset_id": "asset-1"},
            ), patch.object(
                arcane_forge, "upload_registered_image", side_effect=arcane_forge.ArcaneForgeError("offline")
            ):
                code, output = self.run_cli(
                    workspace,
                    "image",
                    "upload-manifest",
                    "--input",
                    str(manifest),
                    "--result-ledger",
                    str(first_ledger),
                )
            self.assertEqual(code, 2)
            self.assertEqual(json.loads(output)["status"], "partial_failure")
            events = [json.loads(line) for line in first_ledger.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(events[-1]["generation_id"], "gen-1")

            second_ledger = workspace / "second.jsonl"
            with patch.object(arcane_forge, "api_request", return_value={"assets": []}), patch.object(
                arcane_forge, "fetch_image_asset", return_value=asset
            ), patch.object(arcane_forge, "register_external_image") as register, patch.object(
                arcane_forge,
                "upload_registered_image",
                return_value={"image_url": "https://cdn.example/hero.png"},
            ) as upload:
                code, output = self.run_cli(
                    workspace,
                    "image",
                    "upload-manifest",
                    "--input",
                    str(manifest),
                    "--resume-from",
                    str(first_ledger),
                    "--result-ledger",
                    str(second_ledger),
                )
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(output)["completed"], ["hero/v1"])
            register.assert_not_called()
            self.assertEqual(upload.call_args.args[1], "gen-1")

            image.write_bytes(image.read_bytes() + b"changed")
            third_ledger = workspace / "third.jsonl"
            with patch.object(arcane_forge, "api_request", return_value={"assets": []}):
                code, _ = self.run_cli(
                    workspace,
                    "image",
                    "upload-manifest",
                    "--input",
                    str(manifest),
                    "--resume-from",
                    str(second_ledger),
                    "--result-ledger",
                    str(third_ledger),
                )
            self.assertEqual(code, 1)
            self.assertFalse(third_ledger.exists())

    def test_comment_commands_cover_list_add_edit_delete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            responses = [
                {"comments": [], "total": 0},
                {"id": 1, "body": "Review"},
                {"id": 1, "body": "Updated"},
                {"id": 1, "body": None, "is_deleted": True},
            ]
            with patch.object(arcane_forge, "api_request", side_effect=responses) as api_request:
                self.assertEqual(
                    self.run_cli(
                        workspace,
                        "comments",
                        "list",
                        "--project-id",
                        "7",
                        "--resource-type",
                        "image_generation",
                        "--resource-id",
                        "gen-1",
                    )[0],
                    0,
                )
                self.assertEqual(
                    self.run_cli(
                        workspace,
                        "comments",
                        "add",
                        "--project-id",
                        "7",
                        "--resource-type",
                        "project",
                        "--body",
                        "Review",
                    )[0],
                    0,
                )
                self.assertEqual(
                    self.run_cli(
                        workspace,
                        "comments",
                        "edit",
                        "--project-id",
                        "7",
                        "--comment-id",
                        "1",
                        "--body",
                        "Updated",
                    )[0],
                    0,
                )
                self.assertEqual(
                    self.run_cli(
                        workspace,
                        "comments",
                        "delete",
                        "--project-id",
                        "7",
                        "--comment-id",
                        "1",
                    )[0],
                    0,
                )
            self.assertEqual([call.args[1] for call in api_request.call_args_list], ["GET", "POST", "PATCH", "DELETE"])
            self.assertIn("resource_type=image_generation", api_request.call_args_list[0].args[2])

    def test_root_and_bundled_cli_are_byte_identical(self) -> None:
        bundled = ROOT / "skills" / "arcane-forge-game-agent" / "scripts" / "arcane_forge.py"
        self.assertEqual(SCRIPT.read_bytes(), bundled.read_bytes())


if __name__ == "__main__":
    unittest.main()
