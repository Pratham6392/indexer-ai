"""Indexer Report crew definition.

Single agent + single task that analyses factory/pool ABIs off-chain and
produces an indexer_report.md — zero RPC calls, zero gas.
"""

from __future__ import annotations

import os
from typing import List

from crewai import Agent, Crew, Process, Task, LLM
from crewai.project import CrewBase, agent, crew, task
from crewai.agents.agent_builder.base_agent import BaseAgent
from crewai.knowledge.source.json_knowledge_source import JSONKnowledgeSource

from latest_ai.tools.custom_tool import ABIAnalyzerTool

# ── LLM ────────────────────────────────────────────────────────────────────
llm = LLM(
    model="gemini/gemini-2.0-flash",
    temperature=0.1,
)

# ── Embedder (API key from env) ────────────────────────────────────────────
embedder_config = {
    "provider": "google",
    "config": {
        "model": "models/text-embedding-004",
        "api_key": os.environ.get("GOOGLE_API_KEY", ""),
    },
}

# ── Knowledge sources ──────────────────────────────────────────────────────
pool_source = JSONKnowledgeSource(
    file_paths=["uniswap_v2/pool_contract_abi.json"],
)

factory_source = JSONKnowledgeSource(
    file_paths=["uniswap_v2/factory_contract_abi.json"],
)

# ── Tool instances ─────────────────────────────────────────────────────────
abi_analyzer_tool = ABIAnalyzerTool()


@CrewBase
class IndexerReportCrew:
    """Crew that analyses ABIs and produces indexer_report.md."""

    agents: List[BaseAgent]
    tasks: List[Task]

    @agent
    def indexer_agent(self) -> Agent:
        return Agent(
            config=self.agents_config["indexer_agent"],
            verbose=True,
            llm=llm,
            allow_delegation=False,
            tools=[abi_analyzer_tool],
            knowledge_sources=[factory_source, pool_source],
        )

    @task
    def indexer_task(self) -> Task:
        return Task(
            config=self.tasks_config["indexer_task"],
            agent=self.indexer_agent(),
        )

    @crew
    def crew(self) -> Crew:
        return Crew(
            agents=self.agents,
            tasks=self.tasks,
            process=Process.sequential,
            verbose=True,
            embedder=embedder_config,
        )
