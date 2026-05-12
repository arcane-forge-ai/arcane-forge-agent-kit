import io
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


if __name__ == "__main__":
    unittest.main()
