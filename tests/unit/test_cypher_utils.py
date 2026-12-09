"""Tests for cypher_utils module."""

from launchpad.graphdb.cypher_utils import (
    create_node,
    match_edge,
    match_node,
    return_clause,
)


def test_match_node_basic():
    result = match_node("Project", "p")
    assert result == "MATCH (p:Project)"


def test_match_node_with_properties():
    result = match_node("Project", "p", billing_code="fintech_payment_gateway")
    assert "billing_code: 'fintech_payment_gateway'" in result
    assert result.startswith("MATCH (p:Project")


def test_match_edge():
    result = match_edge("Agent", "WORKS_ON", "Project")
    assert "Agent" in result
    assert "WORKS_ON" in result
    assert "Project" in result


def test_create_node():
    result = create_node("Project", "p", billing_code="test", status="active")
    assert result.startswith("CREATE (p:Project")
    assert "billing_code: 'test'" in result


def test_return_clause():
    assert return_clause("n") == "RETURN n"
    assert return_clause("a", "b") == "RETURN a, b"


def test_match_node_escapes_quotes():
    result = match_node("Project", "p", name="it's a test")
    assert "it\\'s a test" in result


def test_match_node_handles_numbers():
    result = match_node("Budget", "b", amount=100)
    assert "amount: 100" in result


def test_match_node_handles_booleans():
    result = match_node("Project", "p", active=True)
    assert "active: true" in result
