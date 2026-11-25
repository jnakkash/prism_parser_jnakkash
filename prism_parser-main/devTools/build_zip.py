"""Build the Azure runtime ZIP from an explicit source allowlist."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

RUNTIME_FILES = (
    "app.py", "ai_agent.py", "bot_storage.py", "figure_store.py", "figure_cards.py", "figure_actions.py", "file_auth.py", "bot_analysis_workflow.py",
    "bot_workflow_outputs.py", "chat_export.py", "intent.py", "tool_evidence.py", "config.py",
    "start_server.py",
    "startup.sh", "requirements.txt", "pyproject.toml", "README.md", "LICENSE",
)
DEV_ONLY_PACKAGES = {
    "agent-framework", "azure-ai-agentserver-core",
    "azure-ai-agentserver-agentframework", "agent-dev-cli", "debugpy",
}


def build_prod_requirements(src_path='requirements.txt'):
    """Read requirements.txt and return lines with dev-only packages removed."""
    lines = []
    with open(src_path, encoding="utf-8") as f:
        skip_next_blank = False
        for line in f:
            raw = line.strip()
            # Check if this line installs a dev-only package
            pkg_name = raw.split('>=')[0].split('==')[0].split('<')[0].split('[')[0].strip()
            if pkg_name in DEV_ONLY_PACKAGES:
                skip_next_blank = True
                continue
            # Skip comment lines that describe dev-only sections
            if raw.startswith('#') and any(d in raw.lower() for d in ['agent framework', 'agent dev cli', 'debugpy', 'vs code debugger']):
                skip_next_blank = True
                continue
            if skip_next_blank and raw == '':
                skip_next_blank = False
                continue
            skip_next_blank = False
            lines.append(line)
    return ''.join(lines)

def main() -> None:
    output = Path("devTools/build/deploy.zip")
    output.parent.mkdir(parents=True, exist_ok=True)
    package_files = sorted(
        file for file in Path("prism_extractor").rglob("*")
        if file.is_file()
        and (file.suffix == ".py" or file.name == "py.typed")
    ) + sorted(
        file for file in Path("skills").rglob("*")
        if file.is_file() and file.suffix in {".py", ".md", ".json"}
    )
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        for file in [*(Path(name) for name in RUNTIME_FILES), *package_files]:
            if not file.is_file() or file.resolve() != Path.cwd().resolve() / file:
                raise ValueError(f"Missing or redirected deployment source: {file}")
            name = file.as_posix()
            if name == "requirements.txt":
                archive.writestr(name, build_prod_requirements())
            elif name == "startup.sh":
                archive.writestr(name, file.read_bytes().replace(b"\r\n", b"\n"))
            else:
                archive.write(file, name)
    print(f"Created {output} ({output.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
