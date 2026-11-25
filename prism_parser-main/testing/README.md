<!-- Note 1: This testing/ directory uses an exploratory testing approach rather
     than a formal test framework like pytest.  The scripts here are standalone
     Python files that can be run individually to probe specific aspects of the
     parser.  This is common during early development of file-format parsers
     where the format itself is being reverse-engineered and you need ad-hoc
     scripts to inspect structures.  For regression testing, see
     test_prism_extractor.py which uses more structured assertions.  -->

# Testing Files

This folder contains various test and debugging scripts used during development of the Prism extractor.

## Test Scripts

- `test_prism_extractor.py` - Basic functionality tests
- `test_table_names.py` - Tests for meaningful table name extraction
- `test_meaningful_names.py` - Validation of meaningful table access

## Debug Scripts

<!-- Note 2: The "debug_" and "examine_" prefix convention distinguishes
     exploration scripts from "test_" scripts.  Debug scripts print internal
     state to help developers understand the parsed data structures, while
     test scripts verify correctness with assertions.  The "check_" scripts
     sit in between — they validate structural expectations without formal
     pass/fail assertions.  -->

- `debug_metadata.py` - Debugging document metadata extraction
- `examine_x_axis.py` - X-axis data structure analysis

## Check Scripts

- `check_data_sheets.py` - Examine data sheet JSON structure
- `check_sheet_files.py` - Analyze sheet file contents
- `check_sheet_metadata.py` - Check sheet metadata structure
- `check_structure.py` - Overall document structure analysis
- `check_table_names.py` - Table name mapping verification
- `check_table_objects.py` - Table object structure analysis

These files were used for development and debugging purposes and can be run to validate the extractor functionality or investigate Prism file structure.
