"""Tests for graphdb client helper functions."""

from launchpad.graphdb.client import (
    _parse_agtype,
    _props_to_cypher,
    _value_to_cypher,
    is_age_concurrent_modification_error,
)


def test_value_to_cypher_string():
    assert _value_to_cypher("hello") == "'hello'"


def test_value_to_cypher_string_escapes():
    assert _value_to_cypher("it's") == "'it\\'s'"


def test_value_to_cypher_int():
    assert _value_to_cypher(42) == "42"


def test_value_to_cypher_bool():
    assert _value_to_cypher(True) == "true"
    assert _value_to_cypher(False) == "false"


def test_value_to_cypher_none():
    assert _value_to_cypher(None) == "null"


def test_props_to_cypher_empty():
    assert _props_to_cypher(None) == ""
    assert _props_to_cypher({}) == ""


def test_props_to_cypher():
    result = _props_to_cypher({"name": "test", "count": 5})
    assert "name: 'test'" in result
    assert "count: 5" in result


def test_parse_agtype_none():
    assert _parse_agtype(None) == {}


def test_parse_agtype_dict():
    assert _parse_agtype({"key": "val"}) == {"key": "val"}


def test_parse_agtype_json_string():
    result = _parse_agtype('{"id": 1, "name": "test"}')
    assert result == {"id": 1, "name": "test"}


def test_parse_agtype_with_vertex_suffix():
    result = _parse_agtype('{"id": 1}::vertex')
    assert result == {"id": 1}


def test_is_concurrent_error():
    err = Exception("could not serialize access due to concurrent update")
    assert is_age_concurrent_modification_error(err) is True


def test_is_not_concurrent_error():
    err = Exception("connection refused")
    assert is_age_concurrent_modification_error(err) is False
