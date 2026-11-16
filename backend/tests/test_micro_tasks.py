"""
Unit regression tests for Local Deterministic Micro-Tasks in NARAD.
Verifies zero-LLM-token arithmetic resolution across verbal expressions
and mathematical operator syntax.
"""

import pytest
from app.services.micro_tasks import micro_task_service


def test_verbal_multiplication_resolution():
    res = micro_task_service.resolve("Calculate 4829 multiplied by 37")
    assert res is not None
    assert res["status"] == "success"
    assert res["route_reason"] == "deterministic_calculator"
    assert "178673" in res["response"]
    assert any(t["tool"] == "calculator" for t in res["tools_executed"])


def test_verbal_division_and_addition():
    res_div = micro_task_service.resolve("what is 500 divided by 20?")
    assert res_div is not None
    assert res_div["status"] == "success"
    assert "25" in res_div["response"]

    res_add = micro_task_service.resolve("Compute 150 plus 350")
    assert res_add is not None
    assert res_add["status"] == "success"
    assert "500" in res_add["response"]


def test_verbal_subtraction_and_x_operator():
    res_sub = micro_task_service.resolve("1000 minus 450")
    assert res_sub is not None
    assert res_sub["status"] == "success"
    assert "550" in res_sub["response"]

    res_x = micro_task_service.resolve("What is 12 x 12?")
    assert res_x is not None
    assert res_x["status"] == "success"
    assert "144" in res_x["response"]


def test_standard_math_operators():
    res = micro_task_service.resolve("calculate 847 * 392")
    assert res is not None
    assert res["status"] == "success"
    assert "332024" in res["response"]


def test_non_math_returns_none():
    res = micro_task_service.resolve("Tell me a story about space")
    assert res is None
