# Indexer Report Generator

A [CrewAI](https://docs.crewai.com/) pipeline that analyses DeFi protocol ABIs **fully off-chain** and produces a structured `indexer_report.md` — a blueprint for building a production blockchain indexer with zero gas.

Given a factory ABI and a pool/pair ABI, the crew computes cryptographic identifiers deterministically, classifies every ABI item, and writes a report covering discovery strategy, event backfill, real-time monitoring, multicall batching, computed metrics, and edge cases.

**No RPC calls. No transactions. No gas.**

---

## How It Works

```
┌─────────────┐     ┌──────────────────┐     ┌─────────────────────┐
│  CLI / env  │────▶│  IndexerReport   │────▶│  indexer_report.md  │
│  inputs     │     │  Crew (CrewAI)   │     │  (10 sections)      │
└─────────────┘     └────────┬─────────┘     └─────────────────────┘
                             │
              ┌──────────────┼──────────────┐
              ▼              ▼              ▼
        ┌──────────┐  ┌────────────┐  ┌──────────────┐
        │ Gemini   │  │ ABI        │  │ Knowledge    │
        │ 2.0 Flash│  │ Analyzer   │  │ (ABI JSON)   │
        │ (LLM)    │  │ Tool       │  │              │
        └──────────┘  └────────────┘  └──────────────┘
                        eth-utils
                        keccak256
                        (ground truth)
```

### Pipeline stages

| Stage | Component | Responsibility |
|-------|-----------|----------------|
| 1. Input | `main.py` | Collects protocol name, network, contract addresses, and ABI file paths via CLI flags or env vars |
| 2. Orchestration | `crew.py` | Wires a single agent + single task in sequential CrewAI process |
| 3. Ground truth | `ABIAnalyzerTool` | Parses ABIs locally, computes selectors & topic hashes, classifies items — **the LLM never guesses these** |
| 4. Reasoning | `indexer_agent` | Interprets tool output, infers architecture pattern, designs hybrid indexing strategy |
| 5. Output | `indexer_task` | Writes a 10-section markdown report to `generated_report/{protocol_name}/` |

### Design principle: deterministic + LLM

Cryptographic values (4-byte function selectors, keccak256 event topic hashes) are computed by `eth-utils` in `ABIAnalyzerTool`. The LLM's job is interpretation and strategy — it must treat tool output as the single source of truth and never invent selectors or hashes.

---

## Architecture

```mermaid
flowchart LR
    subgraph Input
        CLI["CLI flags"]
        ENV["Env vars"]
    end

    subgraph Crew["IndexerReportCrew"]
        Agent["indexer_agent\n(Gemini 2.0 Flash)"]
        Task["indexer_task"]
        Tool["ABIAnalyzerTool\n(eth-utils)"]
        Knowledge["JSONKnowledgeSource\n(factory + pool ABIs)"]
    end

    subgraph Output
        Report["generated_report/\n{protocol}/indexer_report.md"]
    end

    CLI --> Main["main.py"]
    ENV --> Main
    Main -->|kickoff inputs| Crew
    Agent -->|calls first| Tool
    Agent -->|reads| Knowledge
    Task -->|writes| Report
    Agent --> Task
```

### Key components

**`src/latest_ai/main.py`** — Entry point. Parses CLI/env, builds an inputs dict, and calls `IndexerReportCrew().crew().kickoff()`. Defaults to Uniswap V2 on Ethereum so the pipeline runs out of the box.

**`src/latest_ai/crew.py`** — CrewAI wiring. Configures Gemini LLM, Google text-embedding-004 embedder, JSON knowledge sources, and the ABI Analyzer tool on a single agent.

**`src/latest_ai/tools/custom_tool.py`** — Deterministic ABI parser. For each function and event it:
- Builds canonical signatures (including nested tuple types)
- Computes `0x` + first 4 bytes of keccak256 for selectors
- Computes full keccak256 topic hashes for events
- Tags items: `discovery`, `enumeration`, `state-read`, `creation-event`, `state-change-event`, `admin`, `zero-gas`, etc.

**`src/latest_ai/config/agents.yaml`** — Agent role, goal, and backstory. Defines the DeFi indexing expertise and hard rules (tool-first, no code generation, zero-gas framing).

**`src/latest_ai/config/tasks.yaml`** — Task description with 10 required report sections and `output_file` template.

**`knowledge/`** — Protocol ABI JSON files. Shipped with Uniswap V2 factory and pool ABIs; add new protocols here.

---

## Report sections

The generated `indexer_report.md` contains:

1. **Protocol Overview** — architecture pattern (factory-pool, registry-vault, singleton, etc.)
2. **Factory Function Selectors** — full table with signatures, selectors, mutability, tags
3. **Pool Function Selectors** — same format for the pool contract
4. **Event Catalog** — topic0 hashes, indexed vs data params
5. **Hybrid Indexing Strategy** — backfill (`eth_getLogs`), real-time subscriptions, periodic multicall polling
6. **Static vs Dynamic Parameters** — what to cache forever vs poll/subscribe
7. **Computed Metrics** — spot price, TVL, volume, fee revenue, fee APY formulas
8. **Multicall Batching Plan** — concrete RPC batching examples
9. **Edge Cases and Warnings** — token ordering, MINIMUM_LIQUIDITY, missing ABI entries
10. **Admin / Governance Functions** — state-changing functions with risk notes

---

## Zero-gas design

Every blockchain interaction recommended in the report uses read-only RPC methods:

| Method | Gas | Use case |
|--------|-----|----------|
| `eth_call` | 0 | View/pure function calls |
| `eth_getLogs` | 0 | Historical event log queries |
| Multicall | 0 | Batched `eth_call` via contract |

No transactions are sent. No state is modified.

---

## Prerequisites

- Python 3.10 – 3.13
- [uv](https://docs.astral.sh/uv/) (recommended) or pip
- Google API key for Gemini (set in `.env`)

---

## Setup

```bash
cp .env.example .env
# Edit .env and set GOOGLE_API_KEY

uv sync
```

---

## Usage

### Default (Uniswap V2 on Ethereum)

```bash
uv run run_crew
```

### Custom protocol

```bash
uv run run_crew \
  --protocol_name curve_v2 \
  --network ethereum \
  --factory_address 0x... \
  --pool_address 0x... \
  --factory_abi_path knowledge/curve_v2/factory_contract_abi.json \
  --pool_abi_path knowledge/curve_v2/pool_contract_abi.json
```

### Via environment variables

```bash
export PROTOCOL_NAME=balancer_v2
export FACTORY_ADDRESS=0x...
export FACTORY_ABI_PATH=knowledge/balancer_v2/factory_contract_abi.json
export POOL_ABI_PATH=knowledge/balancer_v2/pool_contract_abi.json
uv run run_crew
```

### Other commands

```bash
uv run train <n_iterations> <filename>   # train the crew
uv run replay <task_id>                  # replay a task
uv run test <n_iterations> <eval_llm>    # test with evaluation LLM
```

### Output

```
generated_report/{protocol_name}/indexer_report.md
```

---

## Adding a new protocol

1. Create `knowledge/{protocol_name}/` with `factory_contract_abi.json` and `pool_contract_abi.json`.
2. Run the crew with the new paths and contract addresses.
3. Find the report in `generated_report/{protocol_name}/indexer_report.md`.

To use a new protocol as the CrewAI knowledge source (for RAG), update the `file_paths` in `crew.py` or extend the crew to accept dynamic knowledge paths.

---

## Project structure

```
indexer_crewai_template/
├── pyproject.toml              # deps + CLI scripts (run_crew, train, replay, test)
├── .env.example                # GOOGLE_API_KEY + optional overrides
├── knowledge/
│   └── uniswap_v2/
│       ├── factory_contract_abi.json
│       └── pool_contract_abi.json
├── generated_report/           # output (gitignored)
└── src/latest_ai/
    ├── main.py                 # CLI entry point
    ├── crew.py                 # CrewAI agent/task/crew wiring
    ├── config/
    │   ├── agents.yaml         # indexer_agent definition
    │   └── tasks.yaml          # indexer_task + report template
    └── tools/
        └── custom_tool.py      # ABIAnalyzerTool (deterministic keccak)
```

---

## Security

The Google API key is read from the `GOOGLE_API_KEY` environment variable (via `.env`). Never commit API keys to source control. If a key was previously exposed, rotate it immediately.
