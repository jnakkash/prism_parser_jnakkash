<!-- Note 1: CONTRIBUTING.md is a GitHub convention — when a user opens a new
     issue or pull request, GitHub automatically links to this file.  Having
     explicit contribution guidelines reduces friction for new contributors
     and ensures consistent code quality.  The structure below follows common
     open-source patterns: environment setup → workflow → PR process.  -->

# Contributing to Prism Parser

Thank you for your interest in contributing to Prism Parser! This document provides guidelines and information for contributors.

## Getting Started

### Development Environment Setup

1. **Fork and Clone the Repository**

   ```bash
   git clone https://github.com/dualitastx/prism_parser.git
   cd prism_parser
   ```

2. **Set up Virtual Environment**

   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. **Install Development Dependencies**

<!-- Note 2: The ".[dev]" syntax installs the package plus its "dev" optional
     dependency group (defined in pyproject.toml under [project.optional-dependencies]).
     This typically includes linters, formatters, type checkers, and test
     frameworks that aren't needed by end users.  Separating dev dependencies
     from runtime dependencies keeps the production install lightweight.  -->

   ```bash
   pip install -e ".[dev]"
   ```

4. **Install Pre-commit Hooks**

<!-- Note 3: Pre-commit hooks are Git hooks that run automatically before
     each commit.  They catch formatting issues, linting errors, and type
     problems BEFORE code enters the repository — shifting quality checks
     "left" in the development process.  The pre-commit framework
     (pre-commit.com) manages these hooks via a .pre-commit-config.yaml
     file that specifies which checks to run and their versions.  -->

   ```bash
   pre-commit install
   ```

## Development Workflow

### Code Style and Standards

<!-- Note 4: These five tools form a typical Python "quality stack":
     - Black: opinionated formatter (no configuration debates)
     - isort: sorts imports into sections (stdlib, third-party, local)
     - flake8: catches logical errors and style violations
     - mypy: static type checker (catches type mismatches without running code)
     - pytest: test runner with fixtures, parameterization, and plugin ecosystem
     Running all five before submitting ensures consistency across contributors.  -->

We use several tools to maintain code quality:

- **Black**: Code formatting
- **isort**: Import sorting
- **flake8**: Linting
- **mypy**: Type checking
- **pytest**: Testing

Run all checks before submitting:

```bash
# Format code
black prism_extractor/
isort prism_extractor/

# Check linting
flake8 prism_extractor/

# Type checking
mypy prism_extractor/

# Run tests
pytest testing/
```

### Testing

- Write tests for all new functionality
- Maintain test coverage above 85%
- Use descriptive test names
- Include both unit tests and integration tests

Example test structure:

```python
def test_meaningful_table_name_extraction():
    """Test that table names are extracted correctly from metadata."""
    # Arrange
    parser = PrismParser("test_file.prism")

    # Act
    doc = parser.parse()
    result = doc.table_names

    # Assert
    assert result == "Expected Table Name"
```

### Commit Messages

<!-- Note 5: Conventional Commits (conventionalcommits.org) is a specification
     for structured commit messages.  The type prefix (feat, fix, docs...)
     enables automated changelog generation, semantic versioning bumps, and
     easier git log filtering (e.g., "git log --grep='feat:'").  The scope
     in parentheses identifies which module changed.  This convention is
     widely adopted in open-source and makes the git history self-documenting.  -->

Follow conventional commit format:

```
type(scope): description

[optional body]

[optional footer]
```

Types:

- `feat`: New feature
- `fix`: Bug fix
- `docs`: Documentation changes
- `style`: Code style changes (formatting, etc.)
- `refactor`: Code refactoring
- `test`: Adding or updating tests
- `chore`: Maintenance tasks

Examples:

```
feat(extractor): add support for multiindex tables
fix(parser): handle empty table names gracefully
docs(readme): update installation instructions
```

## Project Architecture

### Package Structure

```
prism_extractor/
├── __init__.py                # Exports: PrismParser, PrismDoc, TableModel, AnalysisModel, PrismPlotter
├── parser.py                  # PrismParser — main file parsing entry point
├── cli.py                     # CLI commands (info, list-tables, export, plot, merge)
├── models/
│   ├── __init__.py
│   ├── constants.py           # Parsing constants and enums
│   ├── containers.py          # PrismDoc, TableModel, AnalysisModel containers
│   ├── parsers.py             # Low-level XML parsing helpers
│   └── results.py             # Analysis result models
├── extractors/
│   ├── __init__.py
│   ├── base.py                # Base extraction functionality
│   ├── data.py                # Table/data extraction with X-axis detection
│   └── analysis.py            # Statistical analysis extraction
└── plotting/
    ├── __init__.py
    ├── plotter.py             # PrismPlotter — unified plotting interface
    ├── curves.py              # Fitted curve reconstruction
    └── _sns.py                # Seaborn/matplotlib backend

app.py                         # Teams bot: routes, file consent, tool dispatch
ai_agent.py                    # Azure OpenAI gpt-4o agent with 20 tool functions
config.py                      # Environment configuration
start_server.py                # aiohttp server entrypoint
```

### Design Principles

<!-- Note 6: These five principles align with SOLID and Clean Code practices.
     "Modularity" maps to Single Responsibility — each module does one thing.
     "DRY" prevents logic duplication that leads to inconsistencies.
     "Clear Interfaces" means functions declare their contracts via type hints
     (e.g., def parse(path: str) -> PrismDoc), making the API self-documenting.
     These principles are especially important in this project because the
     library (prism_extractor/) must work independently from the bot (app.py).  -->

1. **Modularity**: Keep components separate and focused
2. **DRY (Don't Repeat Yourself)**: Reuse code through well-designed interfaces
3. **Clear Interfaces**: Use type hints and clear method signatures
4. **Error Handling**: Provide meaningful error messages
5. **Documentation**: Document complex logic and public APIs

## Types of Contributions

### Bug Reports

When reporting bugs, please include:

1. **Description**: Clear description of the issue
2. **Steps to Reproduce**: Detailed steps to reproduce the bug
3. **Expected Behavior**: What you expected to happen
4. **Actual Behavior**: What actually happened
5. **Environment**: Python version, OS, package version
6. **Sample Data**: If possible, provide a minimal example

### Feature Requests

For new features:

1. **Use Case**: Describe the problem you're trying to solve
2. **Proposed Solution**: Your idea for implementing the feature
3. **Alternatives**: Other approaches you've considered
4. **Impact**: How this would benefit users

### Code Contributions

1. **Fork the Repository**: Create your own fork
2. **Create Feature Branch**: `git checkout -b feature/your-feature-name`
3. **Make Changes**: Implement your changes with tests
4. **Run Tests**: Ensure all tests pass
5. **Submit Pull Request**: Create a PR with clear description

### Documentation

Documentation improvements are always welcome:

- Fix typos or unclear explanations
- Add examples or use cases
- Improve API documentation
- Add tutorials or guides

## Pull Request Process

1. **Branch Naming**: Use descriptive branch names

   - `feature/add-new-detector`
   - `fix/handle-empty-tables`
   - `docs/update-api-reference`

2. **PR Description**: Include

   - Summary of changes
   - Related issue numbers
   - Testing approach
   - Breaking changes (if any)

3. **Review Process**:

   - At least one maintainer review required
   - All CI checks must pass
   - Address review feedback promptly

4. **Merge Requirements**:
   - Up-to-date with main branch
   - All tests passing
   - Code review approval
   - Documentation updated (if needed)

## Testing Guidelines

### Test Categories

1. **Unit Tests**: Test individual functions/methods
2. **Integration Tests**: Test component interactions
3. **End-to-End Tests**: Test complete workflows

### Test Data

- Use minimal, focused test data
- Avoid including large or sensitive files
- Create mock data when possible
- Document test data requirements

### Teams workflow changes

- Keep callable names and arguments in `app.py` aligned with the tool schemas
  in `ai_agent.py`. Direct human confirmation stays in Teams message handling.
- Exercise the same owner-scoped tool path through slash commands and the
  model registry. A signed proposal is complete when Teams returns a
  connector activity ID for the preview and any required details card.
  Test missing activity IDs, failed delivery, replaced files and labels
  that resemble spreadsheet formulas.
- Run `MPLBACKEND=Agg python -m pytest` for headless plotting on shells with
  inline environment assignments. On PowerShell set `$env:MPLBACKEND = 'Agg'`
  before running `python -m pytest`.
- If a change adds a runtime module, update `devTools/build_zip.py` and inspect
  the built ZIP. Include the repository license notice and exclude input
  archives, test fixtures, environment files and logs.

### Coverage

- Aim for >85% test coverage
- Focus on critical paths and edge cases
- Test error conditions and edge cases

## Release Process

<!-- Note 7: Semantic versioning (semver.org) encodes compatibility promises
     in version numbers.  MAJOR bumps mean existing code may break (e.g.,
     renamed classes, removed functions).  MINOR bumps add features without
     breaking existing usage.  PATCH bumps fix bugs only.  This project jumped
     from 0.1.0 to 4.0.0 (see CHANGELOG.md) because of the major architecture
     change from slash-commands to AI agent tool-calling.  -->

Releases follow semantic versioning (MAJOR.MINOR.PATCH):

- **MAJOR**: Breaking changes
- **MINOR**: New features (backward compatible)
- **PATCH**: Bug fixes (backward compatible)

## Getting Help

- **Discussions**: Use GitHub Discussions for questions
- **Issues**: Create issues for bugs or feature requests
- **Discord/Slack**: [If available] Real-time chat

## Code of Conduct

Please be respectful and constructive in all interactions. We're committed to providing a welcoming environment for all contributors.

## Recognition

Contributors will be recognized in:

- CHANGELOG.md for significant contributions
- README.md contributors section
- Release notes for major features

Thank you for contributing to Prism Parser!
