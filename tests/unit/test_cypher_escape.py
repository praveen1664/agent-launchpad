"""Tests for comprehensive Cypher string escaping and identifier validation."""

import pytest

from launchpad.graphdb.client import _value_to_cypher
from launchpad.graphdb.cypher_utils import _escape_cypher_string, validate_cypher_identifier


class TestEscapeCypherString:
    def test_escapes_single_quote(self):
        assert _escape_cypher_string("it's") == "it\\'s"

    def test_escapes_double_quote(self):
        assert _escape_cypher_string('say "hi"') == 'say \\"hi\\"'

    def test_escapes_backslash(self):
        assert _escape_cypher_string("path\\to") == "path\\\\to"

    def test_backslash_before_quote(self):
        """Critical injection test: backslash before quote must not cancel the quote escape."""
        result = _escape_cypher_string("test\\' DROP")
        # Backslash escaped first -> \\, then quote escaped -> \'
        assert result == "test\\\\\\' DROP"

    def test_escapes_newlines(self):
        assert _escape_cypher_string("line1\nline2") == "line1\\nline2"

    def test_escapes_carriage_return(self):
        assert _escape_cypher_string("a\rb") == "a\\rb"

    def test_escapes_tab(self):
        assert _escape_cypher_string("a\tb") == "a\\tb"

    def test_strips_null_bytes(self):
        assert _escape_cypher_string("ab\x00cd") == "abcd"

    def test_handles_empty_string(self):
        assert _escape_cypher_string("") == ""

    def test_no_change_for_safe_string(self):
        assert _escape_cypher_string("hello_world") == "hello_world"


class TestValidateCypherIdentifier:
    def test_accepts_simple_label(self):
        assert validate_cypher_identifier("Project") == "Project"

    def test_accepts_underscore_start(self):
        assert validate_cypher_identifier("_private") == "_private"

    def test_accepts_alphanumeric(self):
        assert validate_cypher_identifier("Node123") == "Node123"

    def test_rejects_space(self):
        with pytest.raises(ValueError, match="Invalid Cypher identifier"):
            validate_cypher_identifier("My Node")

    def test_rejects_injection_attempt(self):
        with pytest.raises(ValueError, match="Invalid Cypher identifier"):
            validate_cypher_identifier("Node} RETURN 1//")

    def test_rejects_empty_string(self):
        with pytest.raises(ValueError, match="Invalid Cypher identifier"):
            validate_cypher_identifier("")

    def test_rejects_starts_with_number(self):
        with pytest.raises(ValueError, match="Invalid Cypher identifier"):
            validate_cypher_identifier("123abc")

    def test_rejects_special_chars(self):
        with pytest.raises(ValueError, match="Invalid Cypher identifier"):
            validate_cypher_identifier("node-name")


class TestValueToCypherIntegration:
    def test_string_with_injection_attempt(self):
        result = _value_to_cypher("'; DROP")
        # The single quote is escaped, so the injection is neutralized
        assert result == "'\\'; DROP'"

    def test_boolean_true(self):
        assert _value_to_cypher(True) == "true"

    def test_boolean_false(self):
        assert _value_to_cypher(False) == "false"

    def test_none(self):
        assert _value_to_cypher(None) == "null"

    def test_integer(self):
        assert _value_to_cypher(42) == "42"
