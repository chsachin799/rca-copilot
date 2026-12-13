"""Baselines package (rule-based and single-agent ReAct)."""

from baselines.rule_based import AgentRunResult, run_rule_based
from baselines.single_agent import run_single_agent

__all__ = ["AgentRunResult", "run_rule_based", "run_single_agent"]
