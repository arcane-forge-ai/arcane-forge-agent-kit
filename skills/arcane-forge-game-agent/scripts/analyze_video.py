#!/usr/bin/env python3
"""Agent-only helper. Users provide a clip/destination conversationally, not CLI flags."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from video_analysis.config import ConfigurationError, inside_workspace, load_config


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("status", "analyze"))
    parser.add_argument("--workspace", required=True, help="Explicitly user-selected existing workspace")
    parser.add_argument("--env-file", help="User-selected local credential file; never pass a key")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--video", type=Path)
    source.add_argument("--url")
    parser.add_argument("--creator", default="")
    parser.add_argument("--provenance-note", default="")
    args = parser.parse_args(argv)
    try:
        config = load_config(args.workspace, args.env_file)
        if args.command == "status":
            print(json.dumps(config.public_status(), indent=2))
            return 0 if config.api_key else 2
        if not args.video and not args.url:
            raise ConfigurationError("Provide the user's video file or a public direct-video URL")
        from video_analysis.artifacts import PendingRequest, atomic_json, fingerprint, operation_lock
        from video_analysis.media import MEDIA_VERSION, MediaError, download_public_video, prepare_video, provenance_url, sha256_file
        from video_analysis.provider import AnalysisNeedsReview, DoubaoVideoProvider, PROMPT_VERSION, ProviderFailure
        from video_analysis.schemas import SCHEMA_VERSION

        root = inside_workspace(config.workspace, config.workspace / ".arcane-forge" / "video-analysis")
        if args.url:
            source_dir = root / "sources" / fingerprint(args.url)
            with operation_lock(source_dir):
                video = source_dir / "original.mp4"
                if not video.exists():
                    provenance = {"url": provenance_url(args.url), "creator": args.creator,
                                  "retrieved_at": datetime.now(timezone.utc).isoformat(), "access_status": "retrieving",
                                  "provenance_concerns": args.provenance_note}
                    atomic_json(source_dir / "provenance.json", provenance, secrets=(config.api_key,))
                    try:
                        download_public_video(args.url, video)
                    except MediaError:
                        provenance["access_status"] = "needs_capture"
                        atomic_json(source_dir / "provenance.json", provenance, secrets=(config.api_key,))
                        raise
                    provenance["access_status"] = "public_download"
                    atomic_json(source_dir / "provenance.json", provenance, secrets=(config.api_key,))
        else:
            video = args.video.expanduser().resolve()
        if not video.is_file():
            raise ConfigurationError("The selected local clip does not exist")
        identity = {"source_sha256": sha256_file(video), "model": config.model, "endpoint": config.base_url,
                    "prompt_version": PROMPT_VERSION, "schema_version": SCHEMA_VERSION, "media_version": MEDIA_VERSION}
        analysis_id = fingerprint(identity)
        directory = inside_workspace(config.workspace, root / analysis_id)
        cached = (directory / "analysis.json").exists()
        if not cached and not config.api_key:
            raise ConfigurationError("Configure the Doubao key locally before video analysis")
        with operation_lock(directory):
            atomic_json(directory / "identity.json", identity)
            if not (directory / "source.json").exists():
                atomic_json(directory / "source.json", {"source_path": str(video), "source_url": provenance_url(args.url) if args.url else None,
                            "creator": args.creator, "retrieved_at": datetime.now(timezone.utc).isoformat(),
                            "access_status": "public_download" if args.url else "user_supplied_local_file",
                            "provenance_concerns": args.provenance_note}, secrets=(config.api_key,))
            prepared = prepare_video(video, directory / "media")
            provider = DoubaoVideoProvider(config)
            analysis = provider.analyze(prepared, directory, analysis_id)
        print(json.dumps({"status": "analyzed", "analysis_path": str(directory / "analysis.json"),
                          "analysis_id": analysis.analysis_id, "cache_hit": cached,
                          "provider_calls_this_invocation": provider.calls_made,
                          "cached_requests_reused": provider.cached_requests}, indent=2))
        return 0
    except ConfigurationError as exc:
        print(json.dumps({"status": "needs_configuration", "message": str(exc)}))
        return 2
    except ImportError:
        print(json.dumps({"status": "needs_configuration", "message": "Install the skill's video-requirements.txt in an agent-managed environment"}))
        return 2
    except OSError:
        print(json.dumps({"status": "needs_configuration", "message": "Cannot access the selected workspace or media; check filesystem permissions"}))
        return 2
    except Exception as exc:
        # Do not serialize arbitrary exceptions: they may contain provider bodies or environment secrets.
        name = type(exc).__name__
        states = {"PendingRequest": "needs_reconciliation", "ProviderFailure": "blocked_provider",
                  "MediaError": "needs_capture", "AnalysisNeedsReview": "needs_review"}
        message = str(exc) if name in states else "Local operation failed; inspect permissions, dependencies, or saved artifacts without printing secrets"
        print(json.dumps({"status": states.get(name, "needs_review"), "message": message}))
        return 3


if __name__ == "__main__":
    sys.exit(main())
