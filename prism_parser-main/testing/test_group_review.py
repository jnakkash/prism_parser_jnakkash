import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from types import SimpleNamespace
from zipfile import ZipFile

import pandas as pd
import pytest

from prism_extractor.models.results import DatasetFit, GoodnessOfFit, ParameterResult
from test_hardening import bot


def test_group_confirmation_is_owner_and_revision_bound(bot, sample_prism):
    from microsoft_agents.activity import Activity

    from bot_analysis_workflow import DatasetKey, WorkflowError

    def context(actor, text):
        replies = []

        async def send(message):
            replies.append(message)

        activity = Activity.model_validate({
            "type": "message", "channelId": "msteams", "conversation": {"id": "shared"},
            "from": {"id": actor}, "text": text,
        })
        return SimpleNamespace(activity=activity, send_activity=send), replies

    first, second = "First.prism", "Second.prism"
    owner = bot.turn_owner(context("A", "")[0].activity)
    other = bot.turn_owner(context("B", "")[0].activity)
    turn = bot.TurnFiles(owner)
    turn.uploads.mkdir(parents=True)
    for name in (first, second):
        (turn.uploads / name).write_bytes(sample_prism.read_bytes())
    keys = [DatasetKey(name, "sheet", None, "y") for name in (first, second)]
    groups = pd.DataFrame([{**asdict(keys[0]), "molecule": "Drug A", "donor": "D1"}])

    token = bot.turn_files.set(turn)
    try:
        preview = bot._prepare_analysis_review([first, second], definitions=groups)
        raw = [row for row in preview.review.groups if row.key.analysis_id is None]
        assert [row.display_label for row in raw] == ["Signal", "Signal"]
        assert [row.key for row in raw] == keys
        assert raw[0].fields.molecule == "Drug A"
        assert raw[0].fields.donor == "D1"
        assert raw[0].fields.aggregation_group is None
        assert raw[1].fields.molecule is None
        assert not preview.confirmed
        assert preview.confirmation_commands() == (f"/confirm-analysis {preview.revision}",)
        with pytest.raises(WorkflowError, match="(?i)regenerate"):
            bot._get_analysis_review("invented")
        with pytest.raises(WorkflowError, match="(?i)regenerate"):
            bot._ANALYSIS_REVIEWS.get(other, preview.revision, bot._review_fingerprint)
        assert bot._run_slash_command(f"/confirm-analysis {preview.revision}").startswith("Unknown command")
        assert bot._confirm_analysis_message not in bot.TOOL_REGISTRY.values()
        assert bot._mark_analysis_review_delivered not in bot.TOOL_REGISTRY.values()
        assert not bot._get_analysis_review(preview.revision).confirmed
        assert "deliver" in bot._confirm_analysis_message(preview.confirmation_commands()[0]).lower()
        bot._mark_analysis_review_delivered(preview.revision, {"groups"})
    finally:
        bot.turn_files.reset(token)

    async def send(actor, revision):
        ctx, replies = context(actor, f"/confirm-analysis {revision}")
        await bot.on_message(ctx, None)
        return replies[0]

    async def exercise():
        assert "regenerate" in (await send("B", preview.revision)).lower()
        responses = await asyncio.gather(send("A", preview.revision), send("A", preview.revision))
        assert all(message.startswith("Confirmed groups") for message in responses)  # idempotent: same decision, same revision

    asyncio.run(exercise())
    token = bot.turn_files.set(turn)
    try:
        assert bot._get_analysis_review(preview.revision).confirmed == {"groups"}
        replacement = turn.uploads / "replacement.prism"
        replacement.write_bytes(sample_prism.read_bytes())
        replacement.replace(turn.uploads / first)
        with pytest.raises(WorkflowError, match="changed"):
            bot._get_analysis_review(preview.revision)
        regenerated = bot._prepare_analysis_review([first, second], definitions=groups)
        with pytest.raises(WorkflowError, match="(?i)regenerate"):
            bot._get_analysis_review(preview.revision)
        assert regenerated.revision != preview.revision
    finally:
        bot.turn_files.reset(token)


def test_group_resolver_rejects_missing_duplicate_and_unreviewed_keys():
    from bot_analysis_workflow import DatasetKey
    from prism_extractor.plotting.grouping import GroupResolver

    key = asdict(DatasetKey("a.prism", "sheet", None, "y"))
    columns = tuple(key)
    definitions = pd.DataFrame([{**key, "donor": "first"}])
    with pytest.raises(ValueError, match="missing"):
        GroupResolver(definitions.drop(columns="dataset_id"), columns)
    with pytest.raises(ValueError, match="unique"):
        GroupResolver(pd.concat([definitions, definitions]), columns)
    with pytest.raises(ValueError, match="missing"):
        GroupResolver(definitions.assign(table_id=None), columns)
    resolver = GroupResolver(definitions, columns)
    rows = pd.DataFrame([{**key, "dataset_id": "another"}, key, key])
    with pytest.raises(ValueError, match="No grouping definition"):
        resolver.resolve(rows)
    result = resolver.resolve(rows, allow_unknown=True)
    assert result["donor"].fillna("unknown").tolist() == ["unknown", "first", "first"]


def test_fit_review_retains_exclusions_and_reports_reasons():
    from prism_extractor.plotting.quality import FitFilter

    def fit(estimate, se, lower=8, upper=14):
        return DatasetFit(status="COMPLETED", goodness_of_fit=GoodnessOfFit(r2=0.999),
                          parameters={"Top": ParameterResult(estimates=[estimate], se=[se],
                                                             ci_lower=[lower], ci_upper=[upper],
                                                             ci_level=90)})

    filter_ = FitFilter("Top", max_relative_se=20, max_relative_ci_width=60)
    passed = filter_.evaluate(fit(10, 2))
    assert passed["included"] is True
    assert passed["relative_se_pct"] == pytest.approx(20)
    assert passed["relative_ci_width_pct"] == pytest.approx(60)
    assert passed["ci_level"] == 90
    assert passed["parameter"] == "Top"
    poor = filter_.evaluate(fit(10, 3))
    assert poor["included"] is False and "exceeds" in poor["reason"]
    assert poor["max_relative_se"] == 20
    missing = filter_.evaluate(fit(10, None, lower=None))
    assert missing["included"] is False
    assert "standard error" in missing["reason"] and "confidence interval" in missing["reason"]
    assert missing["ci_level"] == 90
    assert "zero estimate" in filter_.evaluate(fit(0, 2))["reason"]


@pytest.mark.parametrize("metric", ["max_relative_se", "max_relative_ci_width"])
@pytest.mark.parametrize("uncertainty, included", [(7, True), (7.000001, False)])
def test_fit_review_includes_roundoff_at_threshold(metric, uncertainty, included):
    from prism_extractor.plotting.quality import FitFilter

    fit = DatasetFit(parameters={"Top": ParameterResult(
        estimates=[100], se=[uncertainty], ci_lower=[0], ci_upper=[uncertainty],
    )})
    result = FitFilter("Top", **{metric: 7}).evaluate(fit)
    assert result["included"] is included


@pytest.mark.parametrize("upper, included", [(100.2, True), (100.20000000000002, False)])
def test_relative_ci_width_uses_decimal_endpoints(upper, included):
    from prism_extractor.plotting.quality import FitFilter

    fit = DatasetFit(parameters={"Top": ParameterResult(
        estimates=[100], ci_lower=[99.8], ci_upper=[upper],
    )})
    decision = FitFilter("Top", max_relative_ci_width=0.4).evaluate(fit)
    assert decision["included"] is included
    if included:
        assert decision["relative_ci_width_pct"] == 0.4
    else:
        assert decision["relative_ci_width_pct"] > 0.4


def test_review_separately_consumes_group_and_exclusion_decisions():
    from bot_analysis_workflow import DatasetKey, WorkflowError, WorkflowStore, build_review
    from prism_extractor.models.containers import AnalysisModel, PrismDoc, TableModel
    from prism_extractor.models.parsers import DocumentMeta
    from prism_extractor.models.results import NonlinearRegressionResults
    from prism_extractor.plotting.quality import FitFilter

    clock = [0]
    store = WorkflowStore(clock=lambda: clock[0])
    fit = DatasetFit(col_uid="y", fit_uid="model", status="COMPLETED",
                     parameters={"Top": ParameterResult(estimates=[10], se=[3])})
    results = NonlinearRegressionResults()
    results.fits["Drug A"] = fit
    table = TableModel("table", pd.DataFrame({"Drug A": [2]}), column_map={"Drug A": "y"})
    analysis = AnalysisModel("fit", results=results, input_dataset_ids=["y"])
    doc = PrismDoc(DocumentMeta(), tables={"Dose": table}, analyses={"Fitted": analysis})
    key = DatasetKey("a.prism", "table", "fit", "y")
    groups = pd.DataFrame([{**asdict(key), "molecule": "Drug A"}])
    review = build_review({"a.prism": doc}, definitions=groups,
                          fit_filter=FitFilter("Top", max_relative_se=20))
    assert review.exclusion_candidates[0].key == key
    assert review.exclusion_candidates[0].fit_uid == "model"
    assert review.fits[0].decision["relative_se_pct"] == pytest.approx(30)
    assert table.data.loc[0, "Drug A"] == 2

    current = lambda _: "current"
    draft = store.open("owner", {"a.prism": "current"}, review, current)
    assert draft.confirmation_commands() == (
        f"/confirm-analysis {draft.revision} exclusions", f"/confirm-analysis {draft.revision} groups",
    )
    with pytest.raises(WorkflowError, match="groups or exclusions"):
        store.confirm("owner", draft.revision, None, current)
    store.offer("owner", draft.revision, {"groups"}, current)

    def confirm_groups():
        try:
            return store.confirm("owner", draft.revision, "groups", current).confirmed
        except WorkflowError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(lambda _: confirm_groups(), range(2))) == [{"groups"}, {"groups"}]  # idempotent
    with pytest.raises(WorkflowError, match="delivery"):
        store.confirm("owner", draft.revision, "exclusions", current)
    store.offer("owner", draft.revision, {"exclusions"}, current)
    assert store.confirm("owner", draft.revision, "exclusions", current).confirmed == {
        "groups", "exclusions",
    }
    clock[0] = 1800
    with pytest.raises(WorkflowError, match="(?i)regenerate"):
        store.get("owner", draft.revision, current)


def test_first_review_shows_inventory_and_treats_labels_as_data(bot, sample_prism):
    from bot_analysis_workflow import DATASET_KEYS

    turn = bot.TurnFiles("preview-owner")
    turn.uploads.mkdir(parents=True)
    (turn.uploads / sample_prism.name).write_bytes(sample_prism.read_bytes())
    token = bot.turn_files.set(turn)
    try:
        preview = bot._prepare_analysis_review([sample_prism.name, "Missing[options].prism"])
        markdown = bot._format_analysis_review(preview)
        assert "1 table" in markdown and "Signal" in markdown
        assert r"Missing\[options\].prism" in markdown
        assert "Unknown" in markdown and "raw" in markdown and "saved results" in markdown
        assert "/confirm-analysis" not in markdown

        definitions = pd.DataFrame([dict(zip(DATASET_KEYS, (sample_prism.name, "sheet", None, "y")))])
        definitions["molecule"] = "[link](https://example.com) *group*"
        proposed = bot._prepare_analysis_review([sample_prism.name], definitions=definitions)
        markdown = bot._format_analysis_review(proposed)
        assert r"\[link\](https://example.com) \*group\*" in markdown
        assert "molecule" in markdown and "aggregation group" in markdown
        assert f"`/confirm-analysis {proposed.revision}`" in markdown

        definitions["molecule"] = "Line one\nLine two"
        multiline = bot._prepare_analysis_review([sample_prism.name], definitions=definitions)
        command = f"/confirm-analysis {multiline.revision}"
        markdown = bot._format_analysis_review(multiline)
        assert "Line one Line two" in markdown and command not in markdown
        bot._mark_analysis_review_delivered(multiline.revision, {"groups"})
        assert "deliver" in bot._confirm_analysis_message(command).lower()
        bot._mark_analysis_review_delivered(multiline.revision, {"groups"}, full_details=True)
        assert bot._confirm_analysis_message(command).startswith("Confirmed groups")
    finally:
        bot.turn_files.reset(token)


def test_plain_confirm_confirms_the_single_pending_decision(bot, sample_prism):
    from bot_analysis_workflow import DatasetKey

    turn = bot.TurnFiles("plain-owner")
    turn.uploads.mkdir(parents=True)
    (turn.uploads / "A.prism").write_bytes(sample_prism.read_bytes())
    groups = pd.DataFrame([{**asdict(DatasetKey("A.prism", "sheet", None, "y")), "molecule": "Drug A"}])
    token = bot.turn_files.set(turn)
    try:
        assert bot._confirm_analysis_message("confirm") .startswith("Nothing is waiting for confirmation.")
        draft = bot._prepare_analysis_review(["A.prism"], definitions=groups)
        assert "deliver" in bot._confirm_analysis_message("CONFIRM").lower()  # proposal not shown yet
        bot._mark_analysis_review_delivered(draft.revision, {"groups"}, full_details=True)
        assert bot._confirm_analysis_message("I just CONFIRMED IT").startswith("Confirmed groups")
        assert bot._confirm_analysis_message("confirm").startswith("Nothing is waiting for confirmation.")
    finally:
        bot.turn_files.reset(token)


@pytest.mark.parametrize("text", ["confirm", "CONFIRM then", "I just CONFIRMED IT", "confirmed.", "confirm groups"])
def test_plain_confirmation_phrases(bot, text):
    assert bot._is_plain_confirmation(text)


@pytest.mark.parametrize("text", ["can you confirm the EC50?", "confirm that 10362 is a molecule", "dont PEND review"])
def test_confirm_inside_a_question_is_not_a_confirmation(bot, text):
    assert not bot._is_plain_confirmation(text)


def test_plain_confirm_from_non_user_sender_is_refused(bot):
    from microsoft_agents.activity import Activity

    replies = []

    async def send(message):
        replies.append(message)

    activity = Activity.model_validate({"type": "message", "channelId": "msteams", "conversation": {"id": "c"},
                                        "from": {"id": "A", "role": "bot"}, "text": "confirm"})
    asyncio.run(bot.on_message(SimpleNamespace(activity=activity, send_activity=send), None))
    assert replies == ["Confirmation requires a direct message from the reviewing user."]


def test_confirmation_waits_for_delivery_of_complete_proposal(bot, sample_prism):
    from bot_analysis_workflow import DatasetKey

    turn = bot.TurnFiles("delivery-owner")
    turn.uploads.mkdir(parents=True)
    filenames = [f"Sample {index}.prism" for index in range(6)]
    definitions = []
    for index, name in enumerate(filenames):
        (turn.uploads / name).write_bytes(sample_prism.read_bytes())
        definitions.append({**asdict(DatasetKey(name, "sheet", None, "y")), "molecule": f"M{index}"})

    token = bot.turn_files.set(turn)
    try:
        draft = bot._prepare_analysis_review(filenames, definitions=pd.DataFrame(definitions))
        command = f"/confirm-analysis {draft.revision}"
        assert command not in bot._format_analysis_review(draft)
        assert "deliver" in bot._confirm_analysis_message(command).lower()
        bot._mark_analysis_review_delivered(draft.revision, {"groups"})
        assert "deliver" in bot._confirm_analysis_message(command).lower()
        bot._mark_analysis_review_delivered(draft.revision, {"groups"}, full_details=True)
        assert bot._confirm_analysis_message(command).startswith("Confirmed groups")
    finally:
        bot.turn_files.reset(token)


def test_oversized_saved_fit_id_requires_complete_details(bot, sample_prism):
    from prism_extractor.plotting.quality import FitFilter

    fit_id = "model-" + "字" * 34000
    turn = bot.TurnFiles("long-fit-id-owner")
    turn.uploads.mkdir(parents=True)
    submitted = turn.uploads / sample_prism.name
    submitted.write_bytes(sample_prism.read_bytes())
    with ZipFile(submitted, "a") as archive:
        archive.writestr("analyses/fit/parameters.json", '{"analysisClass":"NONLINEAR_REGRESSION"}')
        archive.writestr("analyses/fit/sheet.json", '{"inputDataSets":[{"uid":"y"}]}')
        archive.writestr("analyses/fit/results.json", json.dumps({"content": {"models": {
            fit_id: {"id": {"col": {"uid": "y", "title": "Signal"}}, "value": {
                "status": "COMPLETED", "parameters": {"Top": {"one": {"value": {"estimate": 10, "se": 3}}}},
            }},
        }}}))
    token = bot.turn_files.set(turn)
    try:
        draft = bot._prepare_analysis_review([sample_prism.name], fit_filter=FitFilter("Top", max_relative_se=20))
        assert draft.review.exclusion_candidates[0].fit_uid == fit_id
        command = f"/confirm-analysis {draft.revision}"
        preview = bot._format_analysis_review(draft)
        assert len(preview.encode()) <= 12_000
        assert "model-" in preview and command not in preview
        assert not bot._inline_review_decisions(draft)
        bot._mark_analysis_review_delivered(draft.revision, {"exclusions"})
        assert "deliver" in bot._confirm_analysis_message(command).lower()
        bot._mark_analysis_review_delivered(draft.revision, {"exclusions"}, full_details=True)
        assert bot._confirm_analysis_message(command).startswith("Confirmed exclusions")
    finally:
        bot.turn_files.reset(token)


def test_multiline_fit_review_preserves_original_metadata_for_signed_details(bot, sample_prism):
    from prism_extractor.plotting.quality import FitFilter

    label = "fit label\n" + "s" * 175
    status = "status\n" + "t" * 175
    equation = "equation\n" + "e" * 175
    turn = bot.TurnFiles("multiline-fit-owner")
    turn.uploads.mkdir(parents=True)
    submitted = turn.uploads / sample_prism.name
    submitted.write_bytes(sample_prism.read_bytes())
    with ZipFile(submitted, "a") as archive:
        archive.writestr("analyses/fit/parameters.json", '{"analysisClass":"NONLINEAR_REGRESSION"}')
        archive.writestr("analyses/fit/sheet.json", '{"inputDataSets":[{"uid":"y"}]}')
        archive.writestr("analyses/fit/results.json", json.dumps({"content": {"models": {
            "model": {"id": {"col": {"uid": "y", "title": label}}, "value": {
                "status": status, "equation": {"one": {"value": equation}},
                "parameters": {"Top": {"one": {"value": {"estimate": 10, "se": 3}}}},
            }},
        }}}))
    token = bot.turn_files.set(turn)
    try:
        draft = bot._prepare_analysis_review([sample_prism.name], fit_filter=FitFilter("Top", max_relative_se=20))
        fit = draft.review.exclusion_candidates[0]
        command = f"/confirm-analysis {draft.revision}"
        assert command not in bot._format_analysis_review(draft)
        assert (fit.display_label, fit.status, fit.equation) == (label, status, equation)
        bot._mark_analysis_review_delivered(draft.revision, {"exclusions"})
        assert "deliver" in bot._confirm_analysis_message(command).lower()
        bot._mark_analysis_review_delivered(draft.revision, {"exclusions"}, full_details=True)
        assert bot._confirm_analysis_message(command).startswith("Confirmed exclusions")
    finally:
        bot.turn_files.reset(token)


def test_same_proposal_keeps_its_revision_and_a_change_makes_a_new_one():
    from bot_analysis_workflow import DatasetKey, WorkflowError, WorkflowStore, build_review
    from prism_extractor.models.containers import AnalysisModel, PrismDoc, TableModel
    from prism_extractor.models.parsers import DocumentMeta
    from prism_extractor.models.results import NonlinearRegressionResults

    fit = DatasetFit(col_uid="y", fit_uid="model", status="COMPLETED",
                     parameters={"Top": ParameterResult(estimates=[10], se=[3])})
    results = NonlinearRegressionResults()
    results.fits["Drug A"] = fit
    doc = PrismDoc(DocumentMeta(), tables={"Dose": TableModel("table", pd.DataFrame({"Drug A": [2]}), column_map={"Drug A": "y"})},
                   analyses={"Fitted": AnalysisModel("fit", results=results, input_dataset_ids=["y"])})
    key = DatasetKey("a.prism", "table", "fit", "y")
    review = build_review({"a.prism": doc}, definitions=pd.DataFrame([{**asdict(key), "molecule": "Drug A"}]))
    other = build_review({"a.prism": doc}, definitions=pd.DataFrame([{**asdict(key), "molecule": "Drug B"}]))
    current, store = (lambda _: "current"), WorkflowStore(clock=lambda: 0)
    first = store.open("owner", {"a.prism": "current"}, review, current)
    assert store.open("owner", {"a.prism": "current"}, review, current).revision == first.revision
    store.offer("owner", first.revision, {"groups"}, current)
    store.confirm("owner", first.revision, "groups", current)
    again = store.open("owner", {"a.prism": "current"}, review, current)  # retrieval keeps the confirmation
    assert again.revision == first.revision and "groups" in again.confirmed
    revised = store.open("owner", {"a.prism": "current"}, other, current)
    assert revised.revision != first.revision and not revised.confirmed
    with pytest.raises(WorkflowError, match="(?i)regenerate"):  # the old revision is stale
        store.confirm("owner", first.revision, "groups", current)
    with pytest.raises(WorkflowError, match="(?i)regenerate"):  # and so is an unrelated one
        store.confirm("owner", "0" * 32, "groups", current)
