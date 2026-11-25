"""The Teams Adaptive Card of one figure: image, downloads, and the in-place Customize / Reset / Refresh actions.

The card ``data`` carries only ``verb``, ``figure_id``, ``revision`` and the inputs, never an identity: the bot
decides who may act from the incoming activity (``figure_actions``).
"""

from __future__ import annotations

import time

from config import DefaultConfig
from bot_storage import asset_url
from figure_store import FigureRecord, Revision
from prism_extractor.plotting import theme

MAX_SERIES_ROWS = 12
SERIES_NOTICE = "Only the first 12 series can be styled here; ask in chat for the rest."
FONT_SCALES = (0.8, 0.9, 1.0, 1.1, 1.2, 1.4, 1.6)
_DOWNLOADS = (("full", "Save PNG", "primary"), ("svg", "Save SVG", "primary"), ("pdf", "PDF", "secondary"),
              ("data", "Plot data (CSV)", "secondary"), ("provenance", "Provenance (JSON)", "secondary"))
_TEXT_FIELDS = (("title", "Title"), ("subtitle", "Subtitle"), ("caption", "Caption"),
                ("xlabel", "X axis title"), ("ylabel", "Y axis title"))


def customizable(record: FigureRecord) -> bool:
    """Customize and Reset need a recorded tool call, the files it read (so a redraw can be trusted) and fields."""
    return bool(DefaultConfig.ENABLE_FIGURE_CARD_ACTIONS and record.tool and record.sources
                and theme.CUSTOMIZE_FIELDS.get(record.tool))


def _data(record: FigureRecord, verb: str) -> dict:
    return {"verb": verb, "figure_id": record.figure_id, "revision": record.revision}


def _execute(record: FigureRecord, verb: str, title: str) -> dict:
    data = _data(record, verb)
    return {"type": "Action.Execute", "title": title, "verb": verb, "data": data,
            "fallback": {"type": "Action.Submit", "title": title, "data": dict(data)}}


def _choice(title: str, value: str) -> dict:
    return {"title": title, "value": value}


def _choices(options, current: str) -> list[dict]:
    values = list(dict.fromkeys([*([current] if current else []), *options]))
    return [_choice(v, v) for v in values]


def _number(value) -> str:
    return f"{float(value):g}"


def _text_block(text: str, **extra) -> dict:
    return {"type": "TextBlock", "text": text, "wrap": True, **extra}


def _series_rows(rev: Revision) -> list[dict]:
    rows: list[dict] = []
    for i, s in enumerate(rev.series[:MAX_SERIES_ROWS]):
        kinds = set(s.get("kinds") or [])
        bar_only = "bar" in kinds and not kinds & {"points", "line"}
        color = (s.get("color") or "").upper()
        label = s.get("label") or f"Series {i + 1}"
        row = [_text_block(label, weight="Bolder", spacing="Medium"),
               {"type": "Input.ChoiceSet", "id": f"series_{i}_color", "label": "Colour", "style": "compact",
                "value": color, "choices": _choices(theme.SERIES_COLORS, color)},
               {"type": "Input.Text", "id": f"series_{i}_hex", "label": "Or a colour as #RRGGBB",
                "placeholder": "#RRGGBB", "maxLength": 7}]
        if not bar_only:
            marker = s.get("marker") or ""  # an unknown marker stays as drawn until one is chosen
            keep = [] if marker else [_choice("Keep current", "")]
            row += [{"type": "Input.ChoiceSet", "id": f"series_{i}_marker", "label": "Marker", "style": "compact",
                     "value": marker, "choices": keep + [_choice(m, m) for m in theme.SERIES_MARKERS]},
                    {"type": "Input.Toggle", "id": f"series_{i}_filled", "title": "Filled marker",
                     "value": "true" if s.get("filled", True) else "false", "valueOn": "true", "valueOff": "false"}]
        if "line" in kinds:
            width = {"value": float(s["linewidth"])} if s.get("linewidth") else {}
            row.append({"type": "Input.Number", "id": f"series_{i}_linewidth", "label": "Line thickness (0.5 to 6)",
                        "min": 0.5, "max": 6, **width})
        rows.append({"type": "Container", "items": row, "separator": True})
    if len(rev.series) > MAX_SERIES_ROWS:
        rows.append(_text_block(SERIES_NOTICE, isSubtle=True))
    return rows


def _customize(record: FigureRecord, rev: Revision) -> dict:
    allowed = theme.CUSTOMIZE_FIELDS[record.tool]
    shown, args = rev.presentation, record.args
    body: list[dict] = []
    for key, label in _TEXT_FIELDS:
        if key in allowed:
            body.append({"type": "Input.Text", "id": key, "label": label, "maxLength": theme.MAX_TEXT_CHARS,
                         "value": str(shown.get(key) or "")})
    if "legend" in allowed:
        body.append({"type": "Input.ChoiceSet", "id": "legend", "label": "Legend", "style": "compact",
                     "value": shown.get("legend") or "right",
                     "choices": [_choice(v, v) for v in ("right", "below", "none")]})
    if "font_scale" in allowed:
        current = _number(shown.get("font_scale") or 1.0)
        body.append({"type": "Input.ChoiceSet", "id": "font_scale", "label": "Font size", "style": "compact",
                     "value": current, "choices": _choices([_number(v) for v in FONT_SCALES], current)})
    for axis in ("x", "y"):
        if f"{axis}scale" in allowed:
            current = shown.get(f"{axis}scale") or args.get(f"{axis}scale") or "linear"
            body.append({"type": "Input.ChoiceSet", "id": f"{axis}scale", "label": f"{axis.upper()} scale",
                         "style": "compact", "value": current,
                         "choices": [_choice(v, v) for v in ("linear", "log")]})
        if f"{axis}lim" in allowed:
            limits = shown.get(f"{axis}lim") or [None, None]
            for name, value in zip(("min", "max"), limits):
                number = {"value": float(value)} if isinstance(value, (int, float)) else {}
                body.append({"type": "Input.Number", "id": f"{axis}lim_{name}",
                             "label": f"{axis.upper()} {name}imum", **number})
    if "series" in allowed and rev.series:
        body.append({"type": "ActionSet", "actions": [
            {"type": "Action.ToggleVisibility", "title": "Series styles",
             "targetElements": ["series_styles"]}]})
        body.append({"type": "Container", "id": "series_styles", "isVisible": False, "items": _series_rows(rev)})
    return {"type": "AdaptiveCard", "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
            "body": body, "actions": [_execute(record, "figure.customize", "Apply")]}


def _alt(rev: Revision) -> str:
    text = rev.text or {}
    parts = [" ".join(str(text.get(k) or "").split()) for k in ("title", "subtitle")]
    return ". ".join(p for p in parts if p) or "Figure"


def figure_card(record: FigureRecord, *, notice: str | None = None, busy: bool = False) -> dict:
    rev = record.revisions[record.revision]
    subtitle = " ".join(str((rev.text or {}).get("subtitle") or "").split())
    preview = asset_url("plots", rev.folder, rev.files["preview"])
    body: list[dict] = []
    if subtitle:
        body.append(_text_block(subtitle, isSubtle=True, size="Small"))
    body.append({"type": "Image", "url": preview, "size": "Stretch", "altText": _alt(rev),
                 "msTeams": {"allowExpand": True}})
    if busy:
        body.append(_text_block("Updating figure…", weight="Bolder"))
    if notice:
        body.append(_text_block(notice, color="Warning"))
    actions: list[dict] = []
    for role, title, mode in _DOWNLOADS:
        name = rev.files.get(role)
        if name and (not busy or role in ("full", "svg")):  # a busy card keeps the downloads, drops only edits
            action = {"type": "Action.OpenUrl", "title": title, "url": asset_url("exports", rev.folder, name)}
            actions.append({**action, "mode": "secondary"} if mode == "secondary" else action)
    if DefaultConfig.ENABLE_FIGURE_CARD_ACTIONS:
        if not busy:
            if customizable(record):
                actions.append({"type": "Action.ShowCard", "title": "Customize", "card": _customize(record, rev)})
                if record.revision >= 1:
                    actions.append(_execute(record, "figure.reset", "Reset"))
        actions.append(_execute(record, "figure.refresh_downloads", "Refresh downloads"))
    until = time.strftime("%H:%M", time.gmtime(time.time() + DefaultConfig.ASSET_TTL_SECONDS))
    body.append(_text_block(f"Revision {record.revision + 1} · download links valid until {until} UTC",
                            isSubtle=True, size="Small"))
    return {"$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "type": "AdaptiveCard",
            "version": "1.5", "msteams": {"width": "Full"}, "body": body, "actions": actions}
