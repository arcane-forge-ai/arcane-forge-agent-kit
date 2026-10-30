from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = "video-analysis.v2"
SUMMARY_FIELDS = ("core_loop", "controls", "state", "entities", "progression", "failure_conditions", "reward_conditions", "visual_feedback")
BUCKETS = ("observed_in_video", "likely_inferred", "speculative_extension")


class EvidenceModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class TimedClaim(EvidenceModel):
    claim_id: str = Field(min_length=1)
    start_seconds: Annotated[float, Field(ge=0)]
    end_seconds: Annotated[float, Field(ge=0)]
    detail: str = Field(min_length=1)
    categories: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def ordered(self):
        if self.end_seconds < self.start_seconds:
            raise ValueError("claim end precedes its start")
        return self


class GroundedSummary(EvidenceModel):
    detail: str
    evidence_refs: list[str] = Field(min_length=1)


class AnalysisContent(EvidenceModel):
    observed_in_video: list[TimedClaim] = Field(min_length=1)
    likely_inferred: list[TimedClaim] = Field(default_factory=list)
    speculative_extension: list[TimedClaim] = Field(default_factory=list)
    core_loop: list[GroundedSummary] = Field(min_length=1)
    controls: list[GroundedSummary] = Field(default_factory=list)
    state: list[GroundedSummary] = Field(default_factory=list)
    entities: list[GroundedSummary] = Field(default_factory=list)
    progression: list[GroundedSummary] = Field(default_factory=list)
    failure_conditions: list[GroundedSummary] = Field(default_factory=list)
    reward_conditions: list[GroundedSummary] = Field(default_factory=list)
    visual_feedback: list[GroundedSummary] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def references(self):
        all_ids = [claim.claim_id for bucket in BUCKETS for claim in getattr(self, bucket)]
        if len(all_ids) != len(set(all_ids)):
            raise ValueError("claim IDs must be unique")
        grounded = {claim.claim_id for claim in self.observed_in_video + self.likely_inferred}
        for name in SUMMARY_FIELDS:
            for summary in getattr(self, name):
                if not set(summary.evidence_refs) <= grounded:
                    raise ValueError("summaries must reference observed/inferred claims, not speculative or unknown claims")
        return self


class VideoAnalysis(AnalysisContent):
    schema_version: Literal["video-analysis.v2"] = SCHEMA_VERSION
    analysis_id: str
    source_sha256: str
    source_duration_seconds: Annotated[float, Field(gt=0)]
    model: str
    prompt_version: str
    normalization_warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def within_source(self):
        for bucket in BUCKETS:
            for claim in getattr(self, bucket):
                if claim.end_seconds > self.source_duration_seconds:
                    raise ValueError(f"claim {claim.claim_id} exceeds source duration")
        return self
