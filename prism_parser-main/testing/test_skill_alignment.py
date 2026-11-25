"""Skills, routing, schemas, handlers and deployment must describe the same capabilities."""

import inspect
import re
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest

from test_agent_output_claims import ai_agent  # noqa: F401
from test_hardening import APP_ROOT, bot  # noqa: F401

SKILLS = APP_ROOT / "skills"
TOOLISH = re.compile(r"`((?:build|edit|plot|review|render|inventory|query|export|list|show|merge|parse|analyze)_[a-z_]+)`")


def _handler(function):
    while hasattr(function, "__wrapped__"):
        function = function.__wrapped__
    return function


def test_every_exposed_tool_has_a_handler_and_the_reverse(bot, ai_agent):  # noqa: F811
    exposed = {tool["function"]["name"] for tool in ai_agent.TOOLS}
    assert exposed == set(bot.TOOL_REGISTRY)
    assert {tool["name"] for tool in ai_agent.RESPONSES_TOOLS} == exposed


def test_required_handler_arguments_are_required_in_the_schema(bot, ai_agent):  # noqa: F811
    for tool in ai_agent.TOOLS:
        name, schema = tool["function"]["name"], tool["function"]["parameters"]
        signature = inspect.signature(_handler(bot.TOOL_REGISTRY[name]))
        parameters = {k: v for k, v in signature.parameters.items() if v.kind not in (v.VAR_POSITIONAL, v.VAR_KEYWORD)}
        properties, required = set(schema.get("properties", {})), set(schema.get("required", []))
        assert properties <= set(parameters), f"{name}: schema names arguments the handler lacks: {properties - set(parameters)}"
        needed = {k for k, v in parameters.items() if v.default is v.empty}
        assert needed <= required, f"{name}: required handler arguments missing from the schema: {needed - required}"
        assert required <= properties, f"{name}: schema requires undeclared arguments"


def test_skills_name_only_tools_that_exist(ai_agent):  # noqa: F811
    exposed = {tool["function"]["name"] for tool in ai_agent.TOOLS}
    for skill in SKILLS.glob("*/SKILL.md"):
        named = set(TOOLISH.findall(skill.read_text(encoding="utf-8")))
        assert named and named <= exposed, f"{skill.parent.name}: {named - exposed}"
    for name in ("build_data_table", "edit_data_table", "plot_data_table", "plot_fit_parameters", "build_fit_table",
                 "build_ecx_table", "plot_table", "render_table_image"):
        assert name in ai_agent.SYSTEM_PROMPT


def test_each_skill_names_its_own_new_tools():
    wanted = {"prism_data_table": {"build_ecx_table"}, "prism_plotting": {"plot_table", "render_table_image"}}
    for skill, tools in wanted.items():
        text = (SKILLS / skill / "SKILL.md").read_text(encoding="utf-8")
        assert tools <= set(TOOLISH.findall(text)), f"{skill} must name {tools}"
        assert "never images" not in text and "never an image" not in text


def test_reference_resources_are_loaded_into_the_prompt(ai_agent):  # noqa: F811
    assert "Reference: metadata rules" in ai_agent.SYSTEM_PROMPT
    assert "annotation_evidence" in ai_agent.SYSTEM_PROMPT and ai_agent.skills_ready() == []


def test_missing_resource_is_reported_and_not_fatal(ai_agent, monkeypatch, tmp_path):  # noqa: F811
    shutil.copytree(SKILLS, tmp_path / "skills")
    (tmp_path / "skills" / "prism_data_table" / "references" / "metadata_rules.md").unlink()
    (tmp_path / "skills" / "prism_plotting" / "SKILL.md").unlink()
    monkeypatch.setattr(ai_agent, "_SKILL_ROOT", tmp_path / "skills")
    text, missing = ai_agent._load_skills()
    assert "skills/prism_plotting/SKILL.md" in missing and "skills/prism_data_table/SKILL.md" not in missing
    assert any(path.endswith("metadata_rules.md") for path in ai_agent.skills_ready())
    assert "Prism data table" in text  # the other skill still loads: fallback behaviour preserved


def test_deployment_zip_ships_skills_resources_and_runtime_modules(tmp_path):
    shutil.copytree(SKILLS, tmp_path / "skills", ignore=shutil.ignore_patterns("__pycache__"))
    (tmp_path / "prism_extractor").mkdir()
    (tmp_path / "prism_extractor/__init__.py").touch()
    (tmp_path / "requirements.txt").write_text("pandas>=1.5\n", encoding="utf-8")
    (tmp_path / "LICENSE").write_bytes((APP_ROOT / "LICENSE").read_bytes())
    for name in ("app.py", "ai_agent.py", "bot_storage.py", "figure_store.py", "figure_cards.py", "figure_actions.py", "file_auth.py", "bot_analysis_workflow.py", "bot_workflow_outputs.py",
                 "chat_export.py", "intent.py", "tool_evidence.py", "config.py", "start_server.py", "startup.sh",
                 "pyproject.toml", "README.md"):
        (tmp_path / name).write_text("pass\n", encoding="utf-8")
    subprocess.run([sys.executable, str(APP_ROOT / "devTools/build_zip.py")], cwd=tmp_path, check=True, capture_output=True)
    with ZipFile(tmp_path / "devTools/build/deploy.zip") as archive:
        names = set(archive.namelist())
    assert {"skills/prism_data_table/SKILL.md", "skills/prism_plotting/SKILL.md", "skills/prism_data_table/rules.json",
            "skills/prism_data_table/references/metadata_rules.md", "skills/prism_data_table/data_table.py",
            "skills/prism_plotting/plotting.py", "intent.py", "tool_evidence.py"} <= names
