"""Build a metadata-only Prism review and bind decisions to an owned revision."""

from collections.abc import Callable, Mapping
from collections import Counter
from dataclasses import asdict, dataclass, fields, replace
from hashlib import sha256
from os import fstat
from pathlib import Path
from threading import Lock
from time import monotonic
from types import MappingProxyType
from typing import Annotated, Literal
from uuid import uuid4

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from prism_extractor.curves import _equation, _input_table
from prism_extractor.models.containers import PrismDoc
from prism_extractor.plotting.grouping import GroupResolver
from prism_extractor.plotting.quality import FitFilter
from prism_extractor.tables import summarize_files


Decision = Literal["groups", "exclusions"]
FileIdentity = Callable[[str], str | None]
MAX_REVIEW_FILES = 10
MAX_REVIEW_ROWS = 2000
_MAX_TEXT = 160
_EXPIRED = "Review unavailable. Regenerate the review preview."
_CHANGED = "A selected file changed or is unavailable. Regenerate the review preview."


class WorkflowError(ValueError):
    """Review error suitable for displaying to the requesting owner."""


@dataclass(frozen=True)
class DatasetKey:
    source_file: str
    table_id: str
    analysis_id: str | None
    dataset_id: str


DATASET_KEYS = tuple(field.name for field in fields(DatasetKey))


@dataclass(frozen=True)
class GroupFields:
    molecule: str | None = None
    construct: str | None = None
    arm: str | None = None
    donor: str | None = None
    condition: str | None = None
    day: str | None = None
    replicate: str | None = None
    aggregation_group: str | None = None


GROUP_FIELDS = tuple(field.name for field in fields(GroupFields))
GroupField = Literal["molecule", "construct", "arm", "donor", "condition", "day", "replicate", "aggregation_group"]
Unit = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
RawTransform = Literal["linear", "log10"]


class WorkflowSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class DatasetSelection(WorkflowSettings):
    source_file: str
    table_id: str
    analysis_id: str | None
    dataset_id: str


class ProposedGroup(DatasetSelection):
    molecule: str | None = None
    construct: str | None = None
    arm: str | None = None
    donor: str | None = None
    condition: str | None = None
    day: str | None = None
    replicate: str | None = None
    aggregation_group: str | None = None


class FitCriteria(WorkflowSettings):
    parameter: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    max_relative_se: Annotated[float, Field(ge=0, allow_inf_nan=False, strict=True, description=(
        "Maximum SE as a PERCENT of the estimate: 50 means 50%, not 0.5."))] | None = None
    max_relative_ci_width: Annotated[float, Field(ge=0, allow_inf_nan=False, strict=True, description=(
        "Maximum CI width as a PERCENT of the estimate: 200 means 200%."))] | None = None


class AggregationMember(DatasetSelection):
    """An explicitly selected physical dataset and saved fit with declared units."""

    analysis_id: str
    fit_uid: str
    x_unit: Unit
    y_unit: Unit
    x_transform: RawTransform

    def key(self) -> DatasetKey:
        return DatasetKey(self.source_file, self.table_id, self.analysis_id, self.dataset_id)


class AggregationSettings(WorkflowSettings):
    members: Annotated[tuple[AggregationMember, ...], Field(min_length=1, max_length=MAX_REVIEW_ROWS)]


@dataclass(frozen=True)
class GroupProposal:
    key: DatasetKey
    display_label: str | None
    fields: GroupFields
    evidence: str

    @property
    def has_fields(self) -> bool:
        return any(getattr(self.fields, name) for name in GROUP_FIELDS)


@dataclass(frozen=True)
class FitReview:
    source_file: str
    analysis_id: str
    col_uid: str | None
    fit_uid: str | None
    key: DatasetKey | None
    display_label: str
    status: str
    equation: str | None
    r2: float | None
    decision: Mapping[str, bool | str | float | None] | None
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class InventoryEntry:
    source_file: str
    tables: int
    analyses: int
    datasets: int
    saved_fits: int


@dataclass(frozen=True)
class Review:
    groups: tuple[GroupProposal, ...]
    fits: tuple[FitReview, ...]
    warnings: tuple[str, ...] = ()
    inventory: tuple[InventoryEntry, ...] = ()
    aggregation: AggregationSettings | None = None

    @property
    def exclusion_candidates(self) -> tuple[FitReview, ...]:
        return tuple(
            fit for fit in self.fits
            if fit.key and fit.fit_uid and fit.decision and not fit.decision["included"]
        )

    @property
    def available_decisions(self) -> frozenset[Decision]:
        choices: set[Decision] = set()
        if any(group.has_fields for group in self.groups):
            choices.add("groups")
        if self.exclusion_candidates:
            choices.add("exclusions")
        return frozenset(choices)


def _group_fields(proposal: Mapping[str, object]) -> GroupFields:
    values = {}
    for name, value in proposal.items():
        if not isinstance(value, str) and pd.api.types.is_scalar(value) and pd.isna(value):
            continue
        if not isinstance(value, str) or not value.strip() or len(value) > _MAX_TEXT:
            raise WorkflowError(f"Group field {name} must be a nonempty string of up to {_MAX_TEXT} characters.")
        values[name] = value.strip()
    return GroupFields(**values)


def _group_proposals(
    labels: Mapping[DatasetKey, str | None], definitions: pd.DataFrame | None,
) -> tuple[GroupProposal, ...]:
    proposed = {}
    if definitions is not None:
        if set(definitions.columns) - set((*DATASET_KEYS, *GROUP_FIELDS)):
            raise WorkflowError("Group definitions contain unsupported fields.")
        GroupResolver(definitions, DATASET_KEYS)
        # A proposal may cover a subset of datasets. Every submitted key must exist.
        # Name the unmatched rows so the agent can correct them (a live replay sent invented IDs).
        unknown = [
            row for row in definitions[list(DATASET_KEYS)].to_dict("records")
            if DatasetKey(**{**row, "analysis_id": None if pd.isna(row["analysis_id"]) else row["analysis_id"]})
            not in labels
        ]
        if unknown:
            examples = "; ".join(
                f"dataset_id {row['dataset_id']} in table_id {row['table_id']} "
                f"(analysis_id {row['analysis_id'] if not pd.isna(row['analysis_id']) else 'null'})"
                for row in unknown[:3]
            )
            raise WorkflowError(
                f"{len(unknown)} definition rows match no dataset in this review, for example {examples}. "
                "Copy identifiers exactly from the review's identifier list and resubmit."
            )
        known_keys = pd.DataFrame(list(labels), columns=DATASET_KEYS)
        GroupResolver(known_keys, DATASET_KEYS).resolve(definitions)
        for row in definitions.to_dict("records"):
            key = DatasetKey(**{name: row.pop(name) for name in DATASET_KEYS})
            if pd.isna(key.analysis_id):
                key = replace(key, analysis_id=None)
            proposed[key] = _group_fields(row)
    # A saved fit and its raw dataset share file, table and dataset, so an unmapped one inherits the
    # other's proposal (raw rows only when all their fits agree). Shown in the preview before confirmation.
    inherited = {}
    for key in labels:
        if key in proposed:
            continue
        if key.analysis_id is not None:
            raw = replace(key, analysis_id=None)
            if raw in proposed:
                inherited[key] = proposed[raw]
        else:
            fits = {fields for other, fields in proposed.items()
                    if other.analysis_id is not None and replace(other, analysis_id=None) == key}
            if len(fits) == 1:
                inherited[key] = fits.pop()

    def evidence(key):
        if key in proposed:
            return "Explicit proposed mapping"
        return "Inherited from the same dataset's mapping" if key in inherited else "Prism display label only"

    return tuple(
        GroupProposal(key, label, proposed.get(key) or inherited.get(key, GroupFields()), evidence(key))
        for key, label in labels.items()
    )


def build_review(
    documents: Mapping[str, PrismDoc], *, definitions: pd.DataFrame | None = None,
    fit_filter: FitFilter | None = None, warnings: tuple[str, ...] = (),
    aggregation: AggregationSettings | None = None,
) -> Review:
    """Inventory supplied documents and propose only explicitly keyed group fields."""
    if fit_filter and len(fit_filter.parameter) > _MAX_TEXT:
        raise WorkflowError(f"Fit parameter name must be at most {_MAX_TEXT} characters.")
    labels: dict[DatasetKey, str | None] = {}
    fits: list[FitReview] = []
    member_transforms = {}
    selected_members = {(member.key(), member.fit_uid) for member in aggregation.members} if aggregation else set()
    for filename, doc in documents.items():
        for table in doc.tables.values():
            titles = {uid: title for title, uid in table.column_map.items()}
            for uid in sorted(table.dataset_ids):
                key = DatasetKey(filename, table.sheet_id, None, uid)
                # The extractor may add suffixes to make duplicate labels displayable.
                metadata = doc.raw_datasets.get(uid)
                original = metadata.get("title") if isinstance(metadata, dict) else None
                labels[key] = original if isinstance(original, str) else titles.get(uid)
                _check_review_rows(len(labels) + len(fits))
        for analysis_key, analysis in doc.analyses.items():
            if analysis.results is None:
                continue
            for fit_key, fit in analysis.results.fits.items():
                _, table = _input_table(doc, analysis_key, analysis, fit)
                key = None
                label = fit.dataset_name or fit_key
                fit_warnings = []
                if table is None or not fit.col_uid:
                    fit_warnings.append("No unique linked input table and dataset.")
                else:
                    key = DatasetKey(filename, table.sheet_id, analysis.analysis_id, fit.col_uid)
                    labels.setdefault(key, label)
                    identity = (key, fit.fit_uid)
                    if identity in selected_members:
                        try:
                            member_transforms[identity] = _equation(fit).x_transform
                        except ValueError:
                            # An explicit raw transform still permits raw statistics for an unsupported fit.
                            pass
                if not fit.fit_uid:
                    fit_warnings.append("No saved fit ID.")
                if fit.status.casefold() != "completed":
                    fit_warnings.append("Saved fit status does not report COMPLETED.")
                if not fit.parameters or any(
                    not any(value is not None for value in parameter.se)
                    or not any(value is not None for value in parameter.ci_lower)
                    or not any(value is not None for value in parameter.ci_upper)
                    for parameter in fit.parameters.values()
                ):
                    fit_warnings.append("Some fit uncertainty is unavailable.")
                fits.append(FitReview(
                    filename, analysis.analysis_id, fit.col_uid, fit.fit_uid, key,
                    label, fit.status, fit.equation or fit.model_name,
                    fit.goodness_of_fit.r2 if fit.goodness_of_fit else None,
                    MappingProxyType(fit_filter.evaluate(fit)) if fit_filter else None,
                    tuple(fit_warnings),
                ))
                _check_review_rows(len(labels) + len(fits))
        _check_review_rows(len(labels) + len(fits))
    inventory = tuple(InventoryEntry(**row) for row in summarize_files(documents).to_dict("records"))
    groups = _group_proposals(labels, definitions)
    if aggregation is not None:
        _validate_members(aggregation, groups, fits, member_transforms)
    return Review(groups, tuple(fits), warnings, inventory, aggregation)


def _validate_members(settings, groups, fits, member_transforms) -> None:
    group_keys = {group.key for group in groups if group.fields.aggregation_group}
    fit_counts = Counter((fit.key, fit.fit_uid) for fit in fits if fit.key and fit.fit_uid)
    physical_keys = set()
    units = {(member.x_unit, member.y_unit) for member in settings.members}
    if len(units) != 1:
        raise WorkflowError("Select members with identical X and Y units.")
    for member in settings.members:
        key = member.key()
        physical = (key.source_file, key.table_id, key.dataset_id)
        if physical in physical_keys:
            raise WorkflowError("Select one fit per physical dataset for aggregation.")
        physical_keys.add(physical)
        identity = (key, member.fit_uid)
        if key not in group_keys or fit_counts[identity] != 1:
            raise WorkflowError("Each aggregation member needs a unique linked saved fit and a proposed aggregation group.")
        known_transform = member_transforms.get(identity)
        if known_transform and known_transform != member.x_transform:
            # Name the saved transform so the agent can correct the member and resubmit (live replay).
            raise WorkflowError(
                f"A proposed X transform disagrees with the saved equation: dataset {key.dataset_id} "
                f"(fit {member.fit_uid}) uses {known_transform} X. Set x_transform to {known_transform} and resubmit."
            )


def approved_definitions(draft: "WorkflowDraft") -> pd.DataFrame:
    if "groups" not in draft.confirmed:
        raise WorkflowError("Grouped output requires confirmed group definitions for this revision.")
    return pd.DataFrame([
        {**asdict(group.key), **asdict(group.fields)}
        for group in draft.review.groups if group.has_fields
    ])


def approved_exclusions(draft: "WorkflowDraft") -> dict[tuple, str]:
    if "exclusions" not in draft.confirmed:
        return {}
    return {
        (*asdict(fit.key).values(), fit.fit_uid): str(fit.decision["reason"])
        for fit in draft.review.exclusion_candidates
    }


def _check_review_rows(count: int) -> None:
    if count > MAX_REVIEW_ROWS:
        raise WorkflowError(f"Review exceeds {MAX_REVIEW_ROWS} dataset and fit records. Select fewer files.")


def file_fingerprint(path: Path, max_bytes: int) -> str | None:
    """Identify the exact accepted file version, including same-content replacements."""
    def identity(stat):
        return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns

    try:
        path_identity = identity(path.stat())
        with path.open("rb") as stream:
            initial = identity(fstat(stream.fileno()))
            if initial[2] > max_bytes:
                return None
            # Windows can report different creation/change times for stat and fstat.
            if initial[2:4] != path_identity[2:4] or (initial[1] and initial[:2] != path_identity[:2]):
                return None
            digest = sha256(repr((str(path.resolve()), path_identity)).encode())
            remaining = initial[2]
            while remaining:
                chunk = stream.read(min(remaining, 1024 * 1024))
                if not chunk:
                    return None
                digest.update(chunk)
                remaining -= len(chunk)
            if initial == identity(fstat(stream.fileno())) and path_identity == identity(path.stat()):
                return digest.hexdigest()
    except (OSError, RuntimeError):
        return None
    return None


@dataclass(frozen=True)
class WorkflowDraft:
    revision: str
    fingerprints: tuple[tuple[str, str], ...]
    review: Review
    expires_at: float
    offered: frozenset[Decision] = frozenset()
    confirmed: frozenset[Decision] = frozenset()
    inputs: str = ""  # digest of the files and proposal: equal inputs are the same proposal, not a new revision

    @property
    def pending(self) -> frozenset[Decision]:
        return self.review.available_decisions - self.confirmed

    def confirmation_commands(self) -> tuple[str, ...]:
        """Commands to show after displaying the full corresponding proposal."""
        command = f"/confirm-analysis {self.revision}"
        if len(self.review.available_decisions) == 1:
            return (command,) if self.pending else ()
        return tuple(f"{command} {decision}" for decision in sorted(self.pending))


class WorkflowStore:
    """Keep one expiring draft per owner with atomic decision consumption."""

    def __init__(self, *, clock: Callable[[], float] = monotonic):
        self._clock = clock
        self._lock = Lock()
        self._drafts: dict[str, WorkflowDraft] = {}

    def open(
        self, owner: str, fingerprints: Mapping[str, str], review: Review, current: FileIdentity,
    ) -> WorkflowDraft:
        if not 0 < len(fingerprints) <= MAX_REVIEW_FILES:
            raise WorkflowError(f"Select between 1 and {MAX_REVIEW_FILES} Prism files.")
        _check_review_rows(len(review.groups) + len(review.fits))
        if len(repr(review)) > 1_000_000:
            raise WorkflowError("Review metadata is too large. Select fewer files.")
        selection = tuple(fingerprints.items())
        if not all(current(name) == expected for name, expected in selection):
            raise WorkflowError(_CHANGED)
        with self._lock:
            now = self._clock()
            self._drafts = {key: draft for key, draft in self._drafts.items() if draft.expires_at > now}
            if len(self._drafts) >= 64 and owner not in self._drafts:
                del self._drafts[min(self._drafts, key=lambda key: self._drafts[key].expires_at)]
            inputs = sha256(repr((selection, review)).encode()).hexdigest()
            existing = self._drafts.get(owner)
            if existing and existing.inputs == inputs:
                return existing  # retrieving the same proposal keeps its revision, delivery and confirmations
            draft = WorkflowDraft(uuid4().hex, selection, review, now + 30 * 60, inputs=inputs)
            self._drafts[owner] = draft
            return draft

    def _require(self, owner: str, revision: str) -> WorkflowDraft:
        draft = self._drafts.get(owner)
        if draft and draft.expires_at <= self._clock():
            del self._drafts[owner]
            draft = None
        if draft is None or draft.revision != revision:
            raise WorkflowError(_EXPIRED)
        return draft

    def pending_revision(self, owner: str) -> str | None:
        """The owner's live draft revision while a decision is still pending."""
        with self._lock:
            draft = self._drafts.get(owner)
            return draft.revision if draft and draft.expires_at > self._clock() and draft.pending else None

    def get(self, owner: str, revision: str, current: FileIdentity) -> WorkflowDraft:
        with self._lock:
            selection = self._require(owner, revision).fingerprints
        # Storage I/O can be slow. The bot's owner turn lock serializes accepted
        # upload replacements with both preview and confirmation for that owner.
        unchanged = all(current(name) == expected for name, expected in selection)
        with self._lock:
            draft = self._require(owner, revision)
            if not unchanged:
                del self._drafts[owner]
                raise WorkflowError(_CHANGED)
            return draft

    def confirm(
        self, owner: str, revision: str, decision: Decision | None, current: FileIdentity,
    ) -> WorkflowDraft:
        self.get(owner, revision, current)
        with self._lock:
            draft = self._require(owner, revision)
            pending = draft.pending
            if decision is None and not pending and draft.confirmed and len(draft.review.available_decisions) == 1:
                decision = next(iter(draft.confirmed))
            if decision in draft.confirmed:
                return draft  # confirming the same decision of the same revision again changes nothing
            if decision is None and len(draft.review.available_decisions) > 1:
                raise WorkflowError("Specify the decision you reviewed, groups or exclusions, after the revision.")
            if decision is None and pending:
                decision = next(iter(pending))
            if decision not in pending:
                raise WorkflowError("No such decision is pending for this revision. Review the current preview.")
            if decision not in draft.offered:
                raise WorkflowError("Confirmation is available after delivery of the complete proposal.")
            updated = replace(draft, confirmed=draft.confirmed | {decision})
            self._drafts[owner] = updated
            return updated

    def offer(self, owner: str, revision: str, decisions: set[Decision], current: FileIdentity) -> WorkflowDraft:
        """Record delivery of proposal details from the trusted message transport."""
        self.get(owner, revision, current)
        with self._lock:
            draft = self._require(owner, revision)
            if not decisions <= draft.review.available_decisions:
                raise WorkflowError("The delivered decisions do not match the current review preview.")
            updated = replace(draft, offered=draft.offered | (decisions & draft.pending))
            self._drafts[owner] = updated
            return updated
