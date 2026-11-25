"""Combine parsed Prism documents into one long table with derived metadata."""

import hashlib
import json
import math
import os
import re
from datetime import date as _date
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
import pandas as pd

from prism_extractor.curves import is_extrapolated, observed_range, predict_from_ecx, transform_x_sources
from prism_extractor.plotting._review import fitted_series
from prism_extractor.tables import summary_by_molecule

RULES = json.loads((Path(__file__).with_name("rules.json")).read_text(encoding="utf-8"))
NATIVE = ["observation_id", "filename", "sheet_id", "table_title", "dataset_id", "Dataset",
          "col_uid", "x", "y", "Replicate", "status"]
ARMS = ["derived_anchor_arm", "derived_affinity_band", "derived_paired_arm"]
FIELDS = ["derived_date", "derived_project_or_assay", "derived_assay_system", "derived_cell_type", "derived_marker_or_readout",
          "derived_condition", "derived_ratio", "derived_donor_group", "derived_operator",
          "derived_molecule", "derived_format_or_valency", *ARMS]
KEY = ["filename", "sheet_id", "dataset_id", "Dataset"]
PARSER_VERSION = "2"  # bump when extraction or transformation changes what a measurement means
EVIDENCE = "annotation_evidence"  # per dataset: the source text each derived value was read from
RULES_FILE = ".prism-table-rules.json"
STYLE_FILE = ".prism-style-map.json"  # color_by field -> {"order": [category, ...]}, beside the rules
# Words users say for a column, mapped to the column that holds it.
ALIASES = {"donor": "derived_donor_group", "readout": "derived_marker_or_readout",
           "marker": "derived_marker_or_readout", "assay": "derived_project_or_assay",
           "project": "derived_project_or_assay", "file": "filename", "table": "table_title",
           "dataset": "Dataset", "label": "Dataset"}
CLEAR = {"", "clear", "none", "remove", "unset"}  # values that remove a user rule instead of setting one
BANDS = {"high": "high", "mid": "medium", "medium": "medium", "low": "low"}
# "CD45(10-mid)/IL2RB(13-lead)" or "CD45(10-high)xCD3": anchor(clone-band), a separator, then the paired arm.
BISPECIFIC = re.compile(r"^\s*([^()/]+?)\s*\(([^()]*?)-(high|mid|medium|low)\)\s*[/x×]\s*(\S.*?)\s*$", re.I)


def fields(table_or_rules):
    """Every derived field: the built-in ones, then columns the user's rules created."""
    if isinstance(table_or_rules, pd.DataFrame):
        extra = [c for c in table_or_rules.columns if c.startswith("derived_") and not c.endswith("_source")]
    else:
        extra = [rule["field"] for rule in table_or_rules]
    return list(dict.fromkeys([*FIELDS, *extra]))


def column(table, name):
    """Resolve a user's word ("donor", "molecule", "file") to a table column."""
    text = str(name).strip()
    for candidate in (text, ALIASES.get(text.lower()), f"derived_{text.lower().replace(' ', '_')}"):
        if candidate in table.columns:
            return candidate
    known = [c.removeprefix("derived_") for c in table.columns if not c.endswith("_source")]
    raise ValueError(f"Unknown column {text!r}. Use one of: {', '.join(known)}.")


def sig(value, digits=3):
    """Text at ``digits`` significant figures; plain decimals between 0.0001 and a million."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return str(value)
    text = f"{value:.{digits}g}"
    if "e" in text and 1e-4 <= abs(value) < 1e6:
        text = f"{float(text):f}".rstrip("0").rstrip(".")
    return text


def _words(words, text):
    """Return each listed word found in text as a whole token, in the list's wording.

    A space or hyphen is optional between letters and digits, so "Ki-67" and "B-cell" match "Ki67" and "B cell".
    """
    found, seen = [], []
    for word in sorted(words, key=len, reverse=True):
        pattern = re.sub(r"(?<=[A-Za-z])(?=\d)|(?<=\d)(?=[A-Za-z])", "[ -]?",
                         re.escape(word).replace(r"\ ", "[ -]?").replace(r"\-", "[ -]?"))
        match = re.search(rf"(?<![A-Za-z0-9]){pattern}(?![A-Za-z])", text, re.IGNORECASE)
        if match and not any(match.group(0).lower() in s.lower() for s in seen):
            seen.append(match.group(0))
            found.append(word)
    return found


_UNITS = "|".join(sorted(map(re.escape, RULES["dose_units"]), key=len, reverse=True))


def _is_dose(title, token):
    """True when every standalone occurrence of the number is a dose ("1000 nM", "50%"), never a donor."""
    spots = list(re.finditer(rf"(?<!\d){token}(?!\d)", title))
    return bool(spots) and all(re.match(rf"\s*(?:{_UNITS})(?![A-Za-z])", title[m.end():]) for m in spots)


def _infer(filename, title, label):
    """Annotate one dataset. Returns {field: (value, source)}."""
    out = {}
    evidence = out["_evidence"] = {}
    date = re.match(r"(?:[A-Za-z]+)?((20\d{2})[-_]?(\d{2})[-_]?(\d{2}))(?!\d)", filename)
    if date:
        try:  # a real calendar date, kept in one spelling; the original token is evidence
            out["derived_date"] = (_date(*map(int, date.groups()[1:])).isoformat(), "source")
            evidence["derived_date"] = date.group(1)
        except ValueError:
            pass
    for item in RULES["file_overrides"]:
        if item["filename_contains"].lower() in filename.lower():
            if item["field"] not in out:
                out[item["field"]] = (item["value"], "rule")
                evidence[item["field"]] = f"filename contains {item['filename_contains']!r}"
    for field, words in (("derived_cell_type", RULES["cell_types"]),
                         ("derived_marker_or_readout", RULES["readouts"]),
                         ("derived_condition", RULES["conditions"])):
        found = _words(words, title)
        if found and field not in out:
            out[field] = ("; ".join(found), "rule")
            evidence[field] = "table title: " + title
        elif found and field == "derived_condition":
            # Keep the file context and the table condition as separate components.
            out[field] = (f"{out[field][0]}; {'; '.join(found)}", "rule")
    ratio = re.findall(r"(?<![\d.])\d+(?:\.\d+)?:\d+(?:\.\d+)?(?![\d.])", title)
    if ratio:
        out["derived_ratio"] = ("; ".join(ratio), "rule")
    prefixes = "|".join(map(re.escape, RULES["donor_prefixes"]))
    # Donor tokens: a 4-digit number standing alone in the title ("Div 1+ 3033"), unless it reads as a year,
    # a dose ("1000 nM IL2"), a date, a ratio or a clone label. A 4-digit token right after a species/donor
    # word, or a known donor, is accepted.
    donors = {t for t in re.findall(r"(?<![\w.:/-])(\d{4})(?![\w.:/-])", title)
              if t in RULES["donor_tokens"] or not 1990 <= int(t) <= 2099}
    donors |= {t for t in re.findall(r"(?<!\d)(\d{4})(?!\d)", title) if t in RULES["donor_tokens"]}
    donors |= set(re.findall(rf"(?<![A-Za-z])(?:{prefixes})[ _-]?(\d{{4}})(?![\d.])", title))
    donors = {t for t in donors if not _is_dose(title, t)}
    if donors:
        evidence["derived_donor_group"] = "table title: " + title
    donors = sorted(f"D{token.zfill(5)}" for token in donors)  # one spelling per donor: D02518
    if len(donors) == 1:
        out["derived_donor_group"] = (donors[0], "rule")
    elif donors:
        out["derived_donor_group"] = ("; ".join(donors), "ambiguous")
    operators = sorted({m for op in RULES["operators"]
                        for m in re.findall(rf"(?<![A-Za-z])({re.escape(op)})(?![A-Za-z])", f"{filename} {title}")})
    if len(operators) == 1:
        out["derived_operator"] = (operators[0], "rule")
    elif operators:
        out["derived_operator"] = ("; ".join(operators), "ambiguous")
    if any(token.lower() in filename.lower() for token in RULES["molecule_from_label_files"]):
        out["derived_molecule"] = (str(label), "rule")
    formats = _words(RULES["formats"], str(label))
    if formats:
        out["derived_format_or_valency"] = ("; ".join(formats), "rule")
    arms = BISPECIFIC.match(str(label))
    # A plain label has no arms to read, so the label itself stands in as the anchor arm.
    anchor, band, paired = ((arms.group(1), BANDS[arms.group(3).lower()], arms.group(4)) if arms
                            else (str(label), "n/a", "n/a"))
    out.update(zip(ARMS, ((anchor, "rule"), (band, "rule"), (paired, "rule"))))
    return out


def _contains(text, part):
    """Case-insensitive substring; a purely numeric part must stand alone, so "251" is not found in "20251215"."""
    text, part = str(text).lower(), str(part).strip().lower()
    return bool(re.search(rf"(?<!\d){re.escape(part)}(?!\d)", text)) if part.isdigit() else part in text


def _matches(rule_where, row):
    where = rule_where or {}
    if where.get("filename") and not _contains(row["filename"], where["filename"]):
        return False
    if where.get("title_contains") and not _contains(row["table_title"], where["title_contains"]):
        return False
    labels = where.get("labels")
    return not labels or str(row["Dataset"]) in {str(label) for label in labels}


def _annotate(registry, user_rules):
    rows, all_fields = [], fields(user_rules)
    for row in registry.to_dict("records"):
        found = _infer(row["filename"], str(row["table_title"]), row["Dataset"])
        for rule in user_rules:
            if _matches(rule.get("where"), row):
                value = str(row["Dataset"]) if rule["value"] == "label" else str(rule["value"])
                found[rule["field"]] = (value, "user")
        evidence = found.pop("_evidence", {})
        for field in all_fields:
            value, source = found.get(field, (None, "missing"))
            row[field], row[f"{field}_source"] = value, source
        row[EVIDENCE] = json.dumps({**evidence, **{f: "user rule" for f in all_fields if found.get(f, ("", ""))[1] == "user"}})
        rows.append(row)
    return pd.DataFrame(rows, columns=[*registry.columns, *(c for f in all_fields for c in (f, f"{f}_source")), EVIDENCE])


def _long(filename, doc):
    frames = []
    for key, table in doc.tables.items():
        frame = table.to_long_format(keep_missing=True) if "XData" in table.data.index.names else table.to_long_format()
        if frame.empty:
            continue
        frame = frame.rename(columns={"dataset": "Dataset", "group": "x"})
        title = table.metadata.get("title") if isinstance(table.metadata.get("title"), str) else key
        frame = frame.assign(filename=filename, table_title=title)
        for column in ("x", "Dataset", "col_uid", "Replicate"):
            if column not in frame:
                frame[column] = "Rep_1" if column == "Replicate" else None
        frames.append(frame)
    return frames


_FINGERPRINTS: dict = {}


def fingerprint(path):
    """Content identity of a source file: {"sha256", "size"}. Cached per file version, so a replaced file is re-read."""
    path = Path(path)
    stat = path.stat()
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    if key not in _FINGERPRINTS:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                digest.update(block)
        if len(_FINGERPRINTS) > 256:
            _FINGERPRINTS.clear()
        _FINGERPRINTS[key] = {"sha256": digest.hexdigest(), "size": stat.st_size}
    return _FINGERPRINTS[key]


def rules_version(user_rules):
    """Version of every metadata rule in force (built-in and user). Changes when an annotation can change."""
    canonical = json.dumps([RULES, list(user_rules)], sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()[:12]


def dataset_revision(fingerprints, rules):
    """One id for this exact table: the source files' contents, the rules and the parser version.

    Observation ids depend only on the source files, so annotation changes never rename a measurement.
    """
    files = sorted((name, f["sha256"]) for name, f in (fingerprints or {}).items())
    return hashlib.sha256(json.dumps([files, rules, PARSER_VERSION]).encode()).hexdigest()[:16]


def build(documents, user_rules=(), fingerprints=None):
    """Return one row per measurement: native columns, then derived fields with their sources.

    ``documents`` maps the user's filename to its parsed PrismDoc.
    """
    frames = [f for name, doc in documents.items() for f in _long(name, doc)]
    if not frames:
        return pd.DataFrame(columns=[*NATIVE, *(c for f in fields(list(user_rules)) for c in (f, f"{f}_source")), EVIDENCE])
    table = pd.concat(frames, ignore_index=True, sort=False)
    table["dataset_id"] = table["col_uid"]
    table["Dataset"] = table["Dataset"].map(lambda v: v if v is None or isinstance(v, str) else str(v))
    y = pd.to_numeric(table["y"], errors="coerce")
    table["status"] = "valid"
    table.loc[y.isna() & table["y"].notna(), "status"] = "invalid"
    table.loc[table["y"].isna(), "status"] = "blank"
    # A source observation is identified by its file content and name, sheet, dataset, replicate and row position, so it
    # does not depend on the order of the selected files or on any annotation.
    prints = fingerprints or {}
    ordinal = table.groupby(["filename", "sheet_id", "col_uid", "Replicate"], dropna=False, sort=False).cumcount()
    table["observation_id"] = [
        "obs-" + hashlib.sha1(f"{prints.get(f, {}).get('sha256', f)}|{f}|{s}|{c}|{r}|{o}".encode()).hexdigest()[:16]
        for f, s, c, r, o in zip(table["filename"], table["sheet_id"], table["col_uid"], table["Replicate"], ordinal)]
    assert table["observation_id"].is_unique, "source observation identity is not unique"
    table = table[NATIVE]
    registry = table[[*KEY, "table_title"]].drop_duplicates(KEY)
    annotated = _annotate(registry, list(user_rules)).drop(columns="table_title")
    # Annotations are per dataset; the join must never multiply observations.
    enriched = table.merge(annotated, on=KEY, how="left", validate="many_to_one")
    assert len(enriched) == len(table), "metadata join changed the observation count"
    by_content = {}
    for name in sorted(enriched["filename"].unique()):
        if name in prints:
            by_content.setdefault(prints[name]["sha256"], []).append(name)
    enriched.attrs.update(rules_version=rules_version(user_rules), revision=dataset_revision(
        prints, rules_version(user_rules)), identical_files=[g for g in by_content.values() if len(g) > 1])
    return enriched


def set_rule(table, user_rules, field, value, where=None):
    """Add a user rule and report how it changes the full table (not a preview)."""
    name = str(field).strip().lower().replace(" ", "_").removeprefix("derived_")
    field = ALIASES.get(name, f"derived_{name}")
    if not field.startswith("derived_") or not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", name):
        raise ValueError(f"A field name is letters, digits and underscores, for example 'arm' or 'batch'; got {name!r}.")
    rule = {"field": field, "value": str(value), "where": where or {}}
    if rule["value"].strip().lower() in CLEAR:
        # Undo: drop the user's rules for this field (only those with the same `where`, when one is given).
        kept = [r for r in user_rules if r["field"] != field or (where and r.get("where") != rule["where"])]
        return kept, {"matched": 0, "updated": 0, "unchanged": 0, "unresolved": [],
                      "removed": len(user_rules) - len(kept)}
    if field not in table:  # a new name creates the column
        table = table.assign(**{field: None})
    datasets = table[[*KEY, "table_title", field]].drop_duplicates(KEY)
    hit = datasets[datasets.apply(lambda row: _matches(rule["where"], row), axis=1)]
    new = hit["Dataset"].astype(str) if rule["value"] == "label" else pd.Series(rule["value"], index=hit.index)
    changed = int(hit[field].astype("string").ne(new.astype("string")).fillna(True).sum())
    wanted = {str(label) for label in (where or {}).get("labels") or ()}
    unresolved = sorted(wanted - set(hit["Dataset"].astype(str)))
    return [*user_rules, rule], {
        "matched": len(hit), "updated": changed, "unchanged": len(hit) - changed, "unresolved": unresolved,
    }


def summary_frame(table, show):
    """The complete groups or missing-annotation table (the chat view shows only its first rows)."""
    all_fields, datasets = fields(table), table.drop_duplicates(KEY)
    if show == "groups":
        rows = [{"category": field.removeprefix("derived_"), "value": value, "source": source,
                 "datasets": part.drop_duplicates(KEY).shape[0], "observations": len(part)}
                for field in all_fields
                for (value, source), part in table.groupby([field, f"{field}_source"], dropna=False)
                if not pd.isna(value)]
        return pd.DataFrame(rows, columns=["category", "value", "source", "datasets", "observations"])
    gaps = [{"filename": r["filename"], "table_title": r["table_title"], "Dataset": r["Dataset"],
             "missing": f.removeprefix("derived_"), "reason": r[f"{f}_source"]}
            for r in datasets.to_dict("records") for f in all_fields if r[f"{f}_source"] in ("missing", "ambiguous")]
    return pd.DataFrame(gaps, columns=["filename", "table_title", "Dataset", "missing", "reason"])


def summary(table, show="preview", per_file=3):
    """Markdown view built from the full table."""
    if table.empty:
        return "The table has no rows."
    FIELDS = fields(table)  # includes columns the user's rules created
    datasets = table.drop_duplicates(KEY)
    head = (f"**{len(table):,} observations** ({int(table.status.eq('valid').sum()):,} valid, "
            f"{int(table.status.eq('blank').sum()):,} blank, {int(table.status.eq('invalid').sum()):,} invalid) "
            f"in {datasets.shape[0]:,} datasets from {table.filename.nunique()} files.")
    twins = "".join("\n" + " and ".join(f"`{n}`" for n in group) + " are identical copies (same content)."
                    for group in table.attrs.get("identical_files", []))
    head += twins
    if show == "groups":
        rows = summary_frame(table, show)
        shown = rows.head(60).to_markdown(index=False) if len(rows) else "No assigned groups."
        more = f"\n\n{len(rows) - 60:,} more groups are in the CSV." if len(rows) > 60 else ""
        return f"{head}\n\n{shown}{more}"
    if show == "missing":
        gaps = summary_frame(table, show)
        shown = gaps.head(40).to_markdown(index=False) if len(gaps) else "Nothing missing."
        more = f"\n\n{len(gaps) - 40:,} more gaps are in the CSV." if len(gaps) > 40 else ""
        return f"{head}\n\n**{len(gaps):,} missing or ambiguous annotations.**\n\n{shown}{more}"
    columns = [c for c in table.columns if not c.endswith("_source") and c not in ("observation_id", "col_uid", EVIDENCE)]
    sample = table.groupby("filename", sort=False).head(per_file)[columns]
    return (f"{head} Showing {len(sample)} rows ({per_file} per file); the download has all rows.\n"
            f"Inferred columns: {', '.join(FIELDS)} (each has a `_source` column in the download).\n\n"
            f"{sample.to_markdown(index=False)}")


def _first(values):
    value = values[0] if values else None
    return float(value) if isinstance(value, (int, float)) else math.nan


def _fit_rows(table, documents):
    """(row start, input table, fit) per saved fit: where it comes from and the dataset's derived fields."""
    registry = table.drop_duplicates(["filename", "dataset_id"]).set_index(["filename", "dataset_id"])[
        ["sheet_id", "table_title", "Dataset", *fields(table)]]
    for filename, document in documents.items():
        sources = transform_x_sources(document)  # a fit of a Transform X result belongs to the raw dataset
        for identity, input_table, fit in fitted_series({filename: document}):
            uid = sources.get(fit.col_uid, fit.col_uid)
            known = (registry.loc[(filename, uid)].to_dict() if (filename, uid) in registry.index
                     else {"table_title": identity["analysis"], "Dataset": fit.dataset_name})
            gof = fit.goodness_of_fit
            yield ({"filename": filename, "analysis": identity["analysis"], "dataset_id": uid,
                    "fit_uid": fit.fit_uid, "fit_status": fit.status, "r2": gof.r2 if gof else None, **known},
                   input_table, fit)


def _saved_parameters(fit):
    """P, P_se and P_rel_se_pct for every saved parameter of ``fit`` (linear midpoints filled from log ones)."""
    row = {}
    for name, parameter in fit.parameters.items():
        # Prism writes "LogIC50" in some files and "logIC50" in others.
        name = f"Log{name[3:]}" if name.lower().startswith("log") else name
        estimate, se = _first(parameter.estimates), _first(parameter.se)
        row[name], row[f"{name}_se"] = estimate, se
        row[f"{name}_rel_se_pct"] = abs(se / estimate) * 100 if estimate and math.isfinite(estimate) else math.nan
    for name in [n for n in row if n.startswith("Log") and f"{n}_se" in row]:
        linear, log, log_se = name[3:], row[name], row[f"{name}_se"]
        if math.isnan(row.get(linear, math.nan)) and math.isfinite(log):
            try:
                row[linear] = 10.0 ** log
            except OverflowError:
                row[linear] = math.inf
        row.setdefault(f"{linear}_se", math.nan)
        # Prism saves an SE for the log midpoint and none for IC50/EC50: SE(log10) x ln 10 is its relative SE.
        if math.isnan(row.get(f"{linear}_rel_se_pct", math.nan)):
            row[f"{linear}_rel_se_pct"] = log_se * math.log(10) * 100
    return row


def fit_table(table, documents):
    """One row per saved fit: where it comes from, the dataset's derived fields, and every saved parameter.

    Each parameter P gets ``P``, ``P_se`` and ``P_rel_se_pct``. Fits are never refitted.
    """
    derived = fields(table)
    rows, names = [], []
    for row, _, fit in _fit_rows(table, documents):
        row.update(_saved_parameters(fit))
        names += [n for n in row if f"{n}_se" in row and n not in names]
        rows.append(row)
    lead = ["filename", "table_title", "analysis", "Dataset", *derived, "fit_status", "r2"]
    measures = [c for n in names for c in (n, f"{n}_se", f"{n}_rel_se_pct")]
    return pd.DataFrame(rows, columns=[*lead, *measures, "sheet_id", "dataset_id", "fit_uid"])


MAX_LEVELS = 20


def _levels(levels, kind):
    if kind not in ("IC", "EC"):
        raise ValueError(f"kind must be IC or EC, not {kind!r}.")
    levels = [float(v) for v in (levels if isinstance(levels, (list, tuple)) else [levels])]
    if not levels:
        raise ValueError("Give at least one level, for example [10, 20, 30, 90].")
    if len(levels) > MAX_LEVELS:
        raise ValueError(f"Give at most {MAX_LEVELS} levels per table.")
    if not all(math.isfinite(v) and 0 < v < 100 for v in levels):
        raise ValueError("Levels must be strictly between 0 and 100 (percent).")
    if len(set(levels)) != len(levels):
        raise ValueError("Levels contain a duplicate.")
    return levels


def _slope(fit):
    return _first(fit.parameters["HillSlope"].estimates) if "HillSlope" in fit.parameters else math.nan


def _own_ecf(start, fit):
    """(F, ECF, analysis title, fit) when ``fit`` saved Prism's ECF and F (a Find-ECanything fit), else None."""
    saved = _saved_parameters(fit)
    if math.isfinite(saved.get("F", math.nan)) and math.isfinite(saved.get("ECF", math.nan)):
        return saved["F"], saved["ECF"], start["analysis"], fit
    return None


def _saved_ecf(entry, kind, level):
    """(ECF, problem) of one saved ECF fit at ``level`` (e.g. "IC90"): no value when Prism did not complete it or its
    F is not that level. IC needs Top > Bottom and a falling curve; EC (percent of the Bottom-to-Top range as given)
    needs Top > Bottom only. The curve falls exactly when (Top - Bottom) * HillSlope < 0."""
    f, value, _, fit = entry
    if fit.status != "COMPLETED":
        return math.nan, f"saved ECF fit not completed ({fit.status})"
    top, bottom = (_first(fit.parameters[n].estimates) if n in fit.parameters else math.nan for n in ("Top", "Bottom"))
    slope = _slope(fit)
    if not all(math.isfinite(v) for v in (top, bottom, slope)) or top == bottom or slope == 0:
        return math.nan, "saved ECF fit has no usable Top, Bottom or HillSlope"
    if kind == "IC" and (top - bottom) * slope > 0:
        return math.nan, "saved ECF fit is an increasing curve; not an IC value"
    if top < bottom:
        return math.nan, f"saved ECF fit has Top below Bottom, so its F = {f:g} is not {level}"
    return value, None


def ecx_table(table, documents, levels, kind="IC"):
    """One row per saved fit and level: the concentration and response at that ECx, with an extrapolation flag.

    ``kind="IC"`` is percent inhibition, so IC10 solves ECx 90 on the Bottom-to-Top scale; ``kind="EC"`` solves the
    level as given. A fit with no value keeps its rows and a ``reason``. Nothing is refitted.

    ``x`` is calculated from the row's saved curve (``x_source`` names it). ``saved_x`` is the ``ECF`` Prism saved in
    another fit of the same file, input table and dataset whose ``F`` equals ``ecx_pct``: Prism's F is the percent of
    the Bottom-to-Top range, so a fit titled IC90 saves F 10, like IC90 here. ``saved_x`` is an unlogged concentration
    like ``x`` (10^LogECF when only the log is saved). It is never filled from ``x``. It stays blank, with
    ``saved_fit`` naming the fit(s) and ``saved_note`` saying why, when there is no match, more than one, or the match
    was not completed by Prism or its F is not this level (IC needs Top > Bottom and a falling curve; EC, the
    Bottom-to-Top percent as given, needs Top > Bottom only). A row
    whose own fit is a saved ECF fit shows only its own ECF, and only at its own F.
    """
    levels, derived, rows = _levels(levels, kind), fields(table), []
    fits, ecf = list(_fit_rows(table, documents)), {}
    for start, input_table, fit in fits:
        entry = _own_ecf(start, fit)
        if entry and input_table is not None:  # without its input table, "same table" cannot be checked
            ecf.setdefault((start["filename"], input_table.sheet_id, start["dataset_id"]), []).append(entry)
    for start, input_table, fit in fits:
        saved, own = _saved_parameters(fit), _own_ecf(start, fit)
        same = [] if own or input_table is None else ecf.get(
            (start["filename"], input_table.sheet_id, start["dataset_id"]), [])
        source = next((f"calculated from the saved {n} fit" for n in ("IC50", "EC50") if n in saved), None)
        midpoint = next((saved[f"{n}_rel_se_pct"] for n in ("IC50", "EC50")
                         if math.isfinite(saved.get(f"{n}_rel_se_pct", math.nan))), math.nan)
        slope = _slope(fit)
        bounds = unverified = None
        try:
            bounds = observed_range(input_table, fit)
        except ValueError:
            unverified = True  # an unsupported equation fails again below, with its own reason
        for level in levels:
            ecx = 100 - level if kind == "IC" else level
            if own:
                matches = [own] if math.isclose(own[0], ecx) else []
                note = ("this row is the saved ECF fit" if matches
                        else f"this row is a saved ECF fit for another level (F = {own[0]:g})")
            else:
                matches = [entry for entry in same if math.isclose(entry[0], ecx)]
                note = (None if len(matches) == 1 else "more than one saved ECF fit for this level" if matches
                        else "no saved ECF fit for this level")
            value = math.nan
            if len(matches) == 1:
                value, problem = _saved_ecf(matches[0], kind, f"{kind}{level:g}")
                note = problem or note
            row = {**start, "level": f"{kind}{level:g}", "ecx_pct": ecx, "x": math.nan, "x_source": None,
                   "saved_x": value, "saved_fit": "; ".join(entry[2] for entry in matches) or None,
                   "saved_note": note,
                   "y": math.nan, "extrapolated": None, "reason": None, "midpoint_rel_se_pct": midpoint}
            if fit.status != "COMPLETED":
                row["reason"] = "fit not completed"
            elif kind == "IC" and slope > 0:
                row["reason"] = "increasing curve; use kind=EC"
            else:
                try:
                    point = predict_from_ecx(fit, ecx)
                except (ValueError, OverflowError) as exc:
                    row["reason"] = str(exc)
                else:
                    row["x"], row["y"], row["x_source"] = point.x, point.y, source
                    row["extrapolated"] = None if unverified else is_extrapolated(fit, point.x, bounds)
            rows.append(row)
    lead = ["filename", "table_title", "analysis", "Dataset", *derived, "fit_uid", "level", "ecx_pct", "x",
            "x_source", "saved_x", "saved_fit", "saved_note", "y", "extrapolated", "reason", "midpoint_rel_se_pct",
            "sheet_id", "dataset_id"]
    return pd.DataFrame(rows, columns=lead).astype({"extrapolated": object})


def ecx_preview(frame, rows=40, digits=3):
    """A small text table for chat: where each fit is from, the level, the calculated concentration, whether it is
    outside the data, and the saved ECF value when any row of ``frame`` has one (those rows come first)."""
    saved = "saved_x" in frame and frame["saved_x"].notna().any()
    if saved:
        frame = pd.concat([frame[frame["saved_x"].notna()], frame[frame["saved_x"].isna()]])
    shown = frame.head(rows)
    flag = shown["extrapolated"].map(lambda v: "" if v is None or v is pd.NA or (isinstance(v, float) and math.isnan(v))
                                     else "yes" if v else "no")
    preview = pd.DataFrame({
        "file": shown["filename"], "table": shown["table_title"], "dataset": shown["Dataset"],
        "level": shown["level"], "calculated x": shown["x"].map(lambda v: sig(v, digits)), "extrapolated": flag})
    if saved:
        preview["saved x"] = shown["saved_x"].map(lambda v: sig(v, digits))
        preview["saved from"] = shown["saved_note"].fillna(shown["saved_fit"]).fillna("")
    preview["y"] = shown["y"].map(lambda v: sig(v, digits))
    preview["midpoint SE %"] = shown["midpoint_rel_se_pct"].map(lambda v: sig(v, digits))
    if shown["reason"].notna().any():
        preview["reason"] = shown["reason"].fillna("")
    return preview


def select_ecx(frame, filters=None, max_relative_se=None):
    """Return (rows to show, {reason: hidden count}). The SE filter uses the fit's midpoint SE, not an SE of the ICx."""
    rows = frame
    for key, wanted in (filters or {}).items():
        wanted = wanted if isinstance(wanted, (list, tuple, set)) else [wanted]
        rows = rows[rows[column(rows, key)].astype(str).isin({str(w) for w in wanted})]
    reason = pd.Series(None, index=rows.index, dtype=object)
    if max_relative_se is not None:
        relative = rows["midpoint_rel_se_pct"].astype(float)
        reason[relative > max_relative_se] = f"SE above {sig(float(max_relative_se))}% of the midpoint estimate"
        reason[relative.isna()] = "no saved SE"
    return rows[reason.isna()], reason.value_counts().sort_index().to_dict()


def parameter_name(fits, parameter):
    """The saved parameter column matching ``parameter``, ignoring case."""
    names = [c[:-3] for c in fits.columns if c.endswith("_se")]
    found = next((n for n in names if n.lower() == str(parameter).strip().lower()), None)
    if found is None:
        raise ValueError(f"No saved parameter {parameter!r}. These fits have: {', '.join(names) or 'none'}.")
    return found


OUTLIER_REASON = "outlier (1.5 x IQR on log10)"
OUTLIER_RULE = ("A fit is an outlier when its log10 estimate lies more than 1.5 x IQR outside the quartiles of its "
                "group ({grouping}). Groups with fewer than 4 fits are not tested.")
OUTLIER_PARAMETERS = ("IC50", "EC50")  # the rule needs a positive, log-scaled estimate
OUTLIER_NOT_APPLIED = "The outlier rule applies to IC50 and EC50 only; it was not applied to {what}."


def select_fits(fits, parameter="IC50", filters=None, max_relative_se=None, outliers=None, group="derived_molecule"):
    """Return (fits to show, {reason: hidden count}). ``max_relative_se`` is a percentage of the estimate.

    ``outliers="iqr"`` also hides fits far outside their ``group`` (a column or list of columns) on the log10 scale,
    after the SE filter and on positive finite estimates only; they are listed in ``kept.attrs["outliers"]``.
    """
    if outliers not in (None, "iqr"):
        raise ValueError(f"outliers must be 'iqr' or left out, not {outliers!r}.")
    name = parameter_name(fits, parameter)
    rows = fits
    for key, wanted in (filters or {}).items():
        wanted = wanted if isinstance(wanted, (list, tuple, set)) else [wanted]
        rows = rows[rows[column(rows, key)].astype(str).isin({str(w) for w in wanted})]
    estimate, relative = rows[name].astype(float), rows[f"{name}_rel_se_pct"].astype(float)
    reason = pd.Series(None, index=rows.index, dtype=object)
    if max_relative_se is not None:
        reason[relative > max_relative_se] = f"SE above {sig(float(max_relative_se))}% of the estimate"
        reason[relative.isna()] = "no saved SE"
        reason[rows["fit_status"].ne("COMPLETED")] = "fit not completed"
    reason[estimate.abs() == math.inf] = "no finite estimate"
    # An agonist fit saves EC50 and no IC50 (and the reverse); that is not a failed fit.
    others = [n for n in ("IC50", "EC50") if n != name and n in rows and rows.loc[estimate.isna(), n].notna().any()]
    reason[estimate.isna()] = f"no saved {name}" + (f" (these fits save {others[0]})" if others else "")
    found, info = [], {"se": max_relative_se, "total": int(reason.isna().sum()), "tested": 0, "few": 0, "flat": 0,
                  "nonpositive": 0, "nokey": 0, "by_label": 0}
    skipped = bool(outliers) and name not in OUTLIER_PARAMETERS
    if outliers and not skipped:
        keys = []
        for g in ([group] if isinstance(group, str) else group):
            col = column(rows, g)
            # An unannotated dataset is grouped by its own label, as fit_matrix and molecule_summary do.
            if col == "derived_molecule":
                info["by_label"] = int((reason.isna() & rows[col].isna() & rows["Dataset"].notna()).sum())
                keys.append(rows[col].fillna(rows["Dataset"]))
            else:
                keys.append(rows[col])
        info["nonpositive"] = int((reason.isna() & estimate.le(0)).sum())
        live = reason.isna() & estimate.gt(0)
        info["nokey"] = int((live & pd.concat(keys, axis=1).isna().any(axis=1)).sum())
        for key, part in rows[live].groupby([k[live] for k in keys], dropna=True):
            if len(part) < 4:
                info["few"] += len(part)
                continue
            logs = np.log10(part[name].astype(float))
            q1, q3 = np.percentile(logs, [25, 75])
            if q3 == q1:
                info["flat"] += len(part)
                continue
            info["tested"] += len(part)
            low, high = q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1)
            far = part[(logs < low) | (logs > high)]
            reason[far.index] = OUTLIER_REASON
            label = " / ".join(map(str, key if isinstance(key, tuple) else (key,)))
            found += [{"filename": r.get("filename"), "table_title": r.get("table_title"), "Dataset": r.get("Dataset"),
                       "estimate": float(r[name]), "lower": float(10 ** low), "upper": float(10 ** high),
                       "group": label} for _, r in far.iterrows()]
    rows = rows.assign(hidden_reason=reason)
    kept = rows[reason.isna()]
    if outliers:
        kept.attrs["outliers"], kept.attrs["outlier_info"] = found, info
        kept.attrs["outlier_skipped"] = name if skipped else None
    return kept, reason.value_counts().sort_index().to_dict()


def outlier_note(kept, grouping="same molecule, same panel", limit=20):
    """The rule, what it dropped and what it did not test, for the reply. Empty when ``outliers`` was not asked for."""
    if "outliers" not in kept.attrs:
        return ""
    if kept.attrs["outlier_skipped"]:
        return OUTLIER_NOT_APPLIED.format(what=kept.attrs["outlier_skipped"])
    found, info = kept.attrs["outliers"], kept.attrs["outlier_info"]
    lines = [OUTLIER_RULE.format(grouping=grouping)]
    lines.append(f"The SE filter was on (above {sig(float(info['se']))}% of the estimate hidden) before the quartiles "
                 "were computed." if info["se"] is not None else
                 "The SE filter was off, so the quartiles were computed on every fit with a positive estimate.")
    if info["by_label"]:
        lines.append(f"{info['by_label']} fits have no molecule assigned and were grouped by their dataset label.")
    if found:
        lines.append(f"Dropped {len(found)} fit(s) by this rule (file | table | dataset | estimate | group bounds):")
        lines += [f"- {r['filename']} | {r['table_title']} | {r['Dataset']} | {sig(r['estimate'])} | "
                  f"{sig(r['lower'])} to {sig(r['upper'])}" for r in found[:limit]]
        if len(found) > limit:
            lines.append(f"and {len(found) - limit} more not listed here.")
    else:
        lines.append("No fit was dropped by this rule.")
    why = [f"{info['few']} in groups of fewer than 4 fits (the rule needs at least 4 fits)" * bool(info["few"]),
           f"{info['flat']} in groups with zero spread (IQR of 0)" * bool(info["flat"]),
           f"{info['nonpositive']} with a non-positive estimate" * bool(info["nonpositive"]),
           f"{info['nokey']} with no molecule or dataset label" * bool(info["nokey"])]
    total = info["few"] + info["flat"] + info["nonpositive"] + info["nokey"]
    if total:
        lines.append(f"Not tested: {total} fits ({'; '.join(w for w in why if w)}).")
    lines.append("This is a screen, not a statistical test: in groups of 4 to 6 fits it can flag a valid fit.")
    return "\n".join(lines)


def fit_matrix(fits, parameter="IC50", rows="derived_molecule", digits=3):
    """{filename: molecules in rows, that file's tables in columns}, estimates at ``digits`` significant figures (None: full precision).

    One matrix per file keeps each narrow enough to read in chat and as an image.
    """
    name = parameter_name(fits, parameter)
    row = column(fits, rows)
    # An unannotated dataset is named by its own label rather than dropped.
    cells = fits.assign(_row=fits[row].fillna(fits["Dataset"]).astype(str),
                        _value=fits[name].map(lambda v: str(v) if digits is None else sig(v, digits)))
    return {filename: part.pivot_table(index="_row", columns="table_title", values="_value", aggfunc="; ".join,
                                       fill_value="").rename_axis(index=row.removeprefix("derived_"), columns=None)
            for filename, part in cells.groupby("filename", sort=True)}


def molecule_summary(fits, parameters=None, digits=3):
    """One row per molecule, with each table's estimate and SE per parameter, built by the library's ``summary_by_molecule``.

    Values keep full precision; ``digits`` is accepted for the chat preview only (see ``summary_preview``).
    Saved fits are used as they are: nothing is refitted.
    """
    wanted = parameters if parameters is not None else [
        n for n in ("IC50", "HillSlope", "Top", "Bottom") if f"{n}_se" in fits]
    names = list(dict.fromkeys(parameter_name(fits, p) for p in wanted))
    if not names:
        raise ValueError("No saved parameter to summarise.")
    # The library reads estimate.<name> columns; an SE is summarised as a second numeric "parameter" beside its estimate.
    label = fits["derived_molecule"].fillna(fits["Dataset"]).astype(str)
    order = [c for n in names for c in (n, f"{n} SE")]
    parts = []
    # One group per saved analysis of a table, so a second analysis (for example IC90) never meets the first.
    for (filename, title, analysis), part in fits.groupby(["filename", "table_title", "analysis"], sort=True, dropna=False):
        molecule = label[part.index]
        # The same molecule on several datasets of one group keeps every row, told apart by dataset (never averaged).
        for suffix in (part["Dataset"], part["Dataset"] + ", " + part["dataset_id"].astype(str)):
            molecule = molecule.where(~molecule.duplicated(keep=False), label[part.index] + " (" + suffix.astype(str) + ")")
        summary = pd.DataFrame({"derived_molecule": molecule}, index=part.index)
        for name in names:
            summary[f"estimate.{name}"], summary[f"estimate.{name} SE"] = part[name], part[f"{name}_se"]
        wide = summary_by_molecule(summary, order, molecule_column="derived_molecule", group_by=[],
                                   molecule_axis="rows", uncertainty="none")[order]
        parts.append(wide.rename(columns=lambda c: f"{filename} | {title} | {analysis} | {c}"))
    return pd.concat(parts, axis=1).sort_index()


def summary_preview(frame, rows=15, digits=3):
    """The molecule summary at ``digits`` significant figures for chat."""
    return frame.head(rows).reset_index().map(lambda v: sig(v, digits) if not isinstance(v, str) else v)


def fit_preview(fits, parameter="IC50", rows=40, digits=3):
    """A small text table for chat or an image: where each fit is from, the estimate, its error and fit quality."""
    name = parameter_name(fits, parameter)
    shown = fits.head(rows)

    def figure(value):
        return sig(value, digits)

    preview = pd.DataFrame({
        "file": shown["filename"], "table": shown["table_title"], "dataset": shown["Dataset"],
        "donor": shown["derived_donor_group"].fillna(""), name: shown[name].map(figure),
        "SE %": shown[f"{name}_rel_se_pct"].map(figure), "R²": shown["r2"].map(figure), "status": shown["fit_status"],
    })
    if "hidden_reason" in shown and shown["hidden_reason"].notna().any():
        preview["hidden"] = shown["hidden_reason"].fillna("")
    return preview


def load_state(folder):
    """The user's selected files and metadata rules; the table is rebuilt from these."""
    try:
        state = json.loads((Path(folder) / RULES_FILE).read_text(encoding="utf-8"))
        if isinstance(state, dict):
            return {"files": list(state.get("files") or []), "rules": list(state.get("rules") or []),
                    "fingerprints": dict(state.get("fingerprints") or {}), "revision": state.get("revision")}
    except (OSError, ValueError):
        pass
    return {"files": [], "rules": [], "fingerprints": {}, "revision": None}


def save_state(folder, state):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=folder, delete=False, encoding="utf-8", suffix=".tmp") as output:
        json.dump(state, output, indent=1)
    os.replace(output.name, folder / RULES_FILE)


def load_styles(folder):
    """The saved category order per color_by field, so a category keeps its color, marker and line."""
    try:
        styles = json.loads((Path(folder) / STYLE_FILE).read_text(encoding="utf-8"))
        if isinstance(styles, dict):
            return {k: v for k, v in styles.items() if isinstance(v, dict) and isinstance(v.get("order"), list)}
    except (OSError, ValueError):
        pass
    return {}


def save_styles(folder, styles):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=folder, delete=False, encoding="utf-8", suffix=".tmp") as output:
        json.dump(styles, output)
    os.replace(output.name, folder / STYLE_FILE)
