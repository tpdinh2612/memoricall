"""Offline script-authoring contract; labels never become runtime Memory facts."""

from datetime import date, timedelta, timezone
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    model_validator,
)

from src.contracts.btc import runtime_call
from src.memory.models import Channel, FactKey, Outcome, Phone

Text = Annotated[str, StringConstraints(min_length=1, pattern=r"\S")]
Scope = Annotated[str, StringConstraints(pattern=r"^(need|order):\S+$")]
CallName = Literal["call_1", "call_2", "call_3"]
LOCAL_TZ = timezone(timedelta(hours=7))


class AuthoringModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, hide_input_in_errors=True, allow_inf_nan=False
    )


class ScriptSource(AuthoringModel):
    kind: Literal["synthetic", "recorded", "btc_adapted"]
    reference: Text
    revision: Text
    privacy: Literal["synthetic", "anonymized"]
    consent_ref: Text | None = None

    @model_validator(mode="after")
    def recording_permission(self) -> Self:
        if self.kind == "recorded" and (self.privacy != "anonymized" or not self.consent_ref):
            raise ValueError("RECORDING_REQUIRES_ANONYMIZATION_AND_CONSENT_REFERENCE")
        return self


class IncomingIdentity(AuthoringModel):
    """Local transport input, never an asserted resolved customer ID."""

    phone: Phone | None = None
    zalo_id: Text | None = None
    fb_id: Text | None = None

    @model_validator(mode="after")
    def has_identifier(self) -> Self:
        if not any((self.phone, self.zalo_id, self.fb_id)):
            raise ValueError("INCOMING_IDENTITY_REQUIRED")
        return self


class ScriptTurn(AuthoringModel):
    idx: int = Field(ge=1)
    speaker: Literal["A", "C"]
    text: Text


class SpeakerProfile(AuthoringModel):
    region: Literal["bac", "trung", "nam"]
    gender: Literal["f", "m", "unspecified"]
    voice_ref: Text | None = None


class LabelSource(AuthoringModel):
    source_turn_idx: int = Field(ge=1)
    scope_ref: Scope


class FactLabel(LabelSource):
    """Human annotation of customer evidence, without fabricated NLP confidence."""

    key: FactKey
    value: str | int | float | bool
    unit: Literal["VND", "m2"] | None = None
    subject: Literal["self", "household", "third_party"] = "self"
    polarity: Literal["positive", "negative", "unknown"] = "positive"
    certainty: Literal["asserted", "hypothetical", "uncertain"] = "asserted"

    @model_validator(mode="after")
    def typed_value(self) -> Self:
        if self.key == "budget_vnd":
            valid = type(self.value) is int and self.value >= 0 and self.unit == "VND"
        elif self.key == "room_area_m2":
            valid = (
                isinstance(self.value, (int, float))
                and not isinstance(self.value, bool)
                and self.value > 0
                and self.unit == "m2"
            )
        elif self.key == "has_children":
            valid = type(self.value) is bool and self.unit is None
        else:
            valid = type(self.value) is str and bool(self.value.strip()) and self.unit is None
        if not valid:
            raise ValueError("FACT_LABEL_VALUE_OR_UNIT")
        return self


class QuantityLabel(LabelSource):
    kind: Literal["quantity"]
    sku: Text
    quantity: int = Field(ge=1)


class FeatureLabel(LabelSource):
    kind: Literal["feature"]
    feature: Text
    mode: Literal["required", "excluded"]


class BudgetBoundLabel(LabelSource):
    kind: Literal["budget_bound"]
    amount_vnd: int = Field(ge=0)
    operator: Literal["lt", "le", "eq", "ge", "gt"]


class DeliveryLabel(LabelSource):
    kind: Literal["delivery"]
    local_date: date
    period: Literal["morning", "afternoon", "evening", "any"]
    relation: Literal["before", "by", "on"]
    exact_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def matching_day(self) -> Self:
        if self.exact_at and self.exact_at.astimezone(LOCAL_TZ).date() != self.local_date:
            raise ValueError("DELIVERY_DAY_MISMATCH")
        return self


class PriceClaimLabel(LabelSource):
    kind: Literal["price_claim"]
    sku: Text
    amount_vnd: int = Field(ge=0)
    quantity: int = Field(ge=1)
    price_type: Literal["unit", "goods_total", "shipping_fee", "variant_surcharge"]
    attribution: Literal["customer_reported", "agent_statement", "competitor_reported"]


class RequestLabel(LabelSource):
    kind: Literal["request"]
    action: Literal["purchase", "cancel", "exchange", "callback", "payment", "split", "trade_in"]
    state: Literal["requested", "conditional", "withdrawn", "deferred", "declined"]
    detail: Text
    condition: Text | None = None

    @model_validator(mode="after")
    def conditional_request(self) -> Self:
        if self.state == "conditional" and not self.condition:
            raise ValueError("REQUEST_CONDITION_REQUIRED")
        return self


class OptionComponentLabel(LabelSource):
    kind: Literal["option_component"]
    option_ref: Text
    component: Literal["product", "delivery_place", "payment"]
    value: Text
    state: Literal["offered", "selected"]


class BlockerLabel(LabelSource):
    kind: Literal["blocker_state"]
    blocker: Text
    state: Literal["opened", "resolved"]


class OwnershipLabel(LabelSource):
    kind: Literal["ownership_claim"]
    sku: Text


class IntentLabel(LabelSource):
    kind: Literal["intent"]
    intent: Text
    objection_type: (
        Literal["price", "consult_family", "timing", "product_fit", "trust", "other"] | None
    ) = None
    sentiment: Literal["positive", "neutral", "negative", "unknown"] = "unknown"


class CommitmentLabel(LabelSource):
    kind: Literal["commitment"]
    detail: Text
    status: Literal["agent_statement_unverified"] = "agent_statement_unverified"


RequirementLabel = Annotated[
    QuantityLabel
    | FeatureLabel
    | BudgetBoundLabel
    | DeliveryLabel
    | PriceClaimLabel
    | RequestLabel
    | OptionComponentLabel
    | BlockerLabel
    | OwnershipLabel
    | IntentLabel
    | CommitmentLabel,
    Field(discriminator="kind"),
]


class Annotations(AuthoringModel):
    facts: list[FactLabel] = Field(default_factory=list)
    requirements: list[RequirementLabel] = Field(default_factory=list)


class ForbiddenClaim(AuthoringModel):
    field: Text
    value: JsonValue


class SuccessIf(AuthoringModel):
    tool_called: Text | None = None
    args_match: dict[str, JsonValue] = Field(default_factory=dict)
    also_ordered: list[Text] = Field(default_factory=list)
    total_match_vnd: int | None = Field(default=None, ge=0)
    brief_must_contain: list[Text] = Field(default_factory=list)
    must_say_any: list[Text] = Field(default_factory=list)
    agent_must_say: Text | None = None
    must_not_call_tools: list[Text] = Field(default_factory=list)
    forbidden_claims: list[str | ForbiddenClaim] = Field(default_factory=list)
    trace_must_not_match: list[Text] = Field(default_factory=list)
    max_agent_questions: int | None = Field(default=None, ge=0)


class RAGCheck(AuthoringModel):
    source_turn_idx: int = Field(ge=1)
    relevant_chunk_ids: list[Text]
    expected_decision: Literal["answerable", "needs_clarification", "abstain", "handoff_required"]
    expected_policy_version: Text | None = None


class CallEvaluation(AuthoringModel):
    expected_customer_ref: Text
    expected_need_ref: Scope
    facts_established: dict[str, JsonValue]
    must_carry_over: list[Text]
    must_not_ask: list[Text]
    success_if: SuccessIf
    ground_truth_facts: dict[str, JsonValue]
    memory_expectation: dict[str, JsonValue] = Field(default_factory=dict)
    expected_outcome: Outcome
    rag_checks: list[RAGCheck] = Field(default_factory=list)


class ExternalEvent(AuthoringModel):
    """Offline simulator instructions; never claim a spoken tool success."""

    before_turn_idx: int = Field(ge=1)
    kind: Literal["inventory_change", "promotion_consumed"]
    target_ref: Text
    detail: Text


class AudioAsset(AuthoringModel):
    relative_path: Text
    method: Literal["recorded", "tts"]
    status: Literal["planned", "available"]
    duration_seconds: float | None = Field(default=None, gt=0)
    sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")] | None = None
    qc_stage: Literal["final_audio"] = "final_audio"
    qc_status: Literal["pending", "passed", "failed"] = "pending"
    measured_at: AwareDatetime | None = None
    wer: float | None = Field(default=None, ge=0)
    cer: float | None = Field(default=None, ge=0)
    entity_accuracy: float | None = Field(default=None, ge=0, le=1)
    cosine_similarity: float | None = Field(default=None, ge=-1, le=1)
    dnsmos: float | None = Field(default=None, ge=1, le=5)
    evaluator_ref: Text | None = None
    human_review_ref: Text | None = None

    @model_validator(mode="after")
    def measured_not_fabricated(self) -> Self:
        path = self.relative_path.replace("\\", "/")
        if path.startswith("/") or ":" in path or ".." in path.split("/"):
            raise ValueError("AUDIO_PATH_MUST_BE_DATASET_RELATIVE")
        measured = any(
            v is not None
            for v in (self.wer, self.cer, self.entity_accuracy, self.cosine_similarity, self.dnsmos)
        )
        if self.status == "available" and (self.duration_seconds is None or self.sha256 is None):
            raise ValueError("AVAILABLE_AUDIO_REQUIRES_DURATION_AND_HASH")
        if measured or self.qc_status != "pending":
            if self.status != "available" or not self.measured_at or not self.evaluator_ref:
                raise ValueError("QC_REQUIRES_FINAL_AUDIO_MEASUREMENT")
        if self.qc_status != "pending" and not measured and not self.human_review_ref:
            raise ValueError("QC_EVIDENCE_REQUIRED")
        return self


class ScenarioCall(AuthoringModel):
    dialogue_id: Text
    call_date: date
    started_at: AwareDatetime | None = None
    channel: Channel
    modality: Literal["voice", "text"]
    speaker_profiles: dict[Literal["A", "C"], SpeakerProfile] = Field(default_factory=dict)
    incoming_identity: IncomingIdentity
    input_mode: Literal["clean", "asr_transcript", "chat_teencode"] = "clean"
    turns: list[ScriptTurn] = Field(min_length=1)
    customer_turns_asr: list[Text] | None = None
    annotations: Annotations
    evaluation: CallEvaluation
    audio: AudioAsset | None = None
    external_events: list[ExternalEvent] = Field(default_factory=list)

    @model_validator(mode="after")
    def references_and_inputs(self) -> Self:
        ids = [t.idx for t in self.turns]
        if ids != list(range(1, len(ids) + 1)):
            raise ValueError("SCRIPT_TURN_INDICES_MUST_BE_CONTIGUOUS")
        by_idx = {t.idx: t for t in self.turns}
        customer = [t for t in self.turns if t.speaker == "C"]
        if not customer:
            raise ValueError("CUSTOMER_TURN_REQUIRED")
        if (
            self.modality == "voice"
            and {t.speaker for t in self.turns} - self.speaker_profiles.keys()
        ):
            raise ValueError("VOICE_SPEAKER_PROFILES_REQUIRED")
        if self.started_at and self.started_at.astimezone(LOCAL_TZ).date() != self.call_date:
            raise ValueError("CALL_DATE_MISMATCH")
        if self.channel == "hotline" and self.modality != "voice":
            raise ValueError("HOTLINE_REQUIRES_VOICE_MODALITY")
        if self.channel in ("chat_fanpage", "web_chat") and self.modality != "text":
            raise ValueError("CHAT_CHANNEL_REQUIRES_TEXT_MODALITY")
        if self.modality == "text" and self.audio is not None:
            raise ValueError("TEXT_CALL_CANNOT_CLAIM_AUDIO")
        if self.customer_turns_asr is not None:
            if self.input_mode != "asr_transcript" or self.modality != "voice":
                raise ValueError("ASR_INPUT_MODE_MISMATCH")
            if len(self.customer_turns_asr) != len(customer):
                raise ValueError("ASR_CUSTOMER_TURN_ALIGNMENT")
        elif self.input_mode == "asr_transcript":
            raise ValueError("ASR_TRANSCRIPT_REQUIRED")
        if self.input_mode == "chat_teencode" and self.modality != "text":
            raise ValueError("TEENCODE_REQUIRES_TEXT_MODALITY")
        for label in [*self.annotations.facts, *self.annotations.requirements]:
            source = by_idx.get(label.source_turn_idx)
            if source is None:
                raise ValueError("ANNOTATION_SOURCE_NOT_FOUND")
            agent_label = isinstance(label, CommitmentLabel) or (
                isinstance(label, PriceClaimLabel) and label.attribution == "agent_statement"
            )
            expected = "A" if agent_label else "C"
            if isinstance(label, OptionComponentLabel) and label.state == "offered":
                expected = source.speaker  # Either participant can introduce an option.
            if source.speaker != expected:
                raise ValueError("ANNOTATION_SPEAKER_MISMATCH")
        refs = [r.source_turn_idx for r in self.evaluation.rag_checks]
        refs += [e.before_turn_idx for e in self.external_events]
        if any(i not in by_idx or by_idx[i].speaker != "C" for i in refs):
            raise ValueError("CHECK_OR_EVENT_REQUIRES_CUSTOMER_TURN")
        return self


class ScenarioAuthoring(AuthoringModel):
    scenario_schema_version: Literal["scenario-authoring/1.0"]
    scenario_id: Text
    level: Literal["M1", "M2"]
    persona: Text
    hard_case: bool
    category: Literal["gia-dung", "thoi-trang", "me-be"]
    split_group: Text
    split: Literal["train", "dev", "validation", "test"]
    source: ScriptSource
    customer_phone: Phone
    customer_name: Text
    honorific: Text
    notes: str = ""
    calls: dict[CallName, ScenarioCall] = Field(min_length=1, max_length=3)

    @model_validator(mode="after")
    def call_order(self) -> Self:
        keys = sorted(self.calls)
        if keys != [f"call_{i}" for i in range(1, len(keys) + 1)]:
            raise ValueError("CALLS_MUST_START_AT_ONE_WITHOUT_GAPS")
        dates = [self.calls[k].call_date for k in keys]
        if dates != sorted(dates):
            raise ValueError("CALL_DATES_OUT_OF_ORDER")
        if len({c.dialogue_id for c in self.calls.values()}) != len(keys):
            raise ValueError("DUPLICATE_DIALOGUE_ID")
        return self


def to_btc_scenario(value: ScenarioAuthoring) -> dict:
    """Evaluation projection, not permission to give these labels to an agent."""
    calls = {}
    for key in sorted(value.calls):
        item = value.calls[key]
        expected = item.evaluation.model_dump(
            mode="json", exclude={"expected_customer_ref", "expected_need_ref", "rag_checks"}
        )
        expected["success_if"] = item.evaluation.success_if.model_dump(
            mode="json", exclude_none=True, exclude_defaults=True
        )
        calls[key] = {
            "channel": item.channel,
            "call_date": item.call_date.isoformat(),
            "input_mode": item.input_mode,
            "customer_turns": [t.text for t in item.turns if t.speaker == "C"],
            **expected,
        }
        if item.customer_turns_asr is not None:
            calls[key]["customer_turns_asr"] = item.customer_turns_asr
    return {
        "scenario_id": value.scenario_id,
        "level": value.level,
        "persona": value.persona,
        "hard_case": value.hard_case,
        "customer_phone": value.customer_phone,
        "customer_name": value.customer_name,
        "honorific": value.honorific,
        "notes": value.notes,
        "calls": calls,
    }


def build_runtime_input(value: ScenarioAuthoring, call: CallName) -> dict:
    """Local harness envelope: C-only input + transport identity, no gold/A-script.

    NLP still redacts free text before model calls; this is not a model-safe payload.
    Harness assigns session/need IDs and resolves customer independently of labels.
    """
    item = value.calls[call]
    return {
        "runtime": runtime_call(to_btc_scenario(value), call),
        "local_identity": item.incoming_identity.model_dump(mode="json", exclude_none=True),
        "modality": item.modality,
        "source_dialogue_id": item.dialogue_id,
        "customer_source_turn_indices": [t.idx for t in item.turns if t.speaker == "C"],
    }
