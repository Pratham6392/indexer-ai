"""Entry points for the Indexer Report crew.

Accepts protocol metadata via CLI flags (with env-var fallbacks) and passes
them as crew inputs.  Defaults match Uniswap V2 so the pipeline works out of
the box without arguments.
"""

import argparse
import os
import sys
import warnings

from latest_ai.crew import IndexerReportCrew

warnings.filterwarnings("ignore", category=SyntaxWarning, module="pysbd")

# ── defaults (Uniswap V2 on Ethereum) ──────────────────────────────────────
_DEFAULTS = {
    "protocol_name": "uniswap_v2",
    "network": "ethereum",
    "factory_address": "0x5C69bEe701ef814a2B6a3EDD4B1652CB9cc5aA6f",
    "pool_address": "",
    "factory_abi_path": "knowledge/uniswap_v2/factory_contract_abi.json",
    "pool_abi_path": "knowledge/uniswap_v2/pool_contract_abi.json",
}


def _build_inputs() -> dict:
    parser = argparse.ArgumentParser(
        description="Run the Indexer Report crew.",
    )
    parser.add_argument("--protocol_name", default=os.getenv("PROTOCOL_NAME", _DEFAULTS["protocol_name"]))
    parser.add_argument("--network", default=os.getenv("NETWORK", _DEFAULTS["network"]))
    parser.add_argument("--factory_address", default=os.getenv("FACTORY_ADDRESS", _DEFAULTS["factory_address"]))
    parser.add_argument("--pool_address", default=os.getenv("POOL_ADDRESS", _DEFAULTS["pool_address"]))
    parser.add_argument("--factory_abi_path", default=os.getenv("FACTORY_ABI_PATH", _DEFAULTS["factory_abi_path"]))
    parser.add_argument("--pool_abi_path", default=os.getenv("POOL_ABI_PATH", _DEFAULTS["pool_abi_path"]))

    args, _ = parser.parse_known_args()
    return vars(args)


def run():
    inputs = _build_inputs()
    try:
        IndexerReportCrew().crew().kickoff(inputs=inputs)
    except Exception as e:
        raise Exception(f"An error occurred while running the crew: {e}")


def train():
    inputs = _build_inputs()
    try:
        IndexerReportCrew().crew().train(
            n_iterations=int(sys.argv[1]),
            filename=sys.argv[2],
            inputs=inputs,
        )
    except Exception as e:
        raise Exception(f"An error occurred while training the crew: {e}")


def replay():
    try:
        IndexerReportCrew().crew().replay(task_id=sys.argv[1])
    except Exception as e:
        raise Exception(f"An error occurred while replaying the crew: {e}")


def test():
    inputs = _build_inputs()
    try:
        IndexerReportCrew().crew().test(
            n_iterations=int(sys.argv[1]),
            eval_llm=sys.argv[2],
            inputs=inputs,
        )
    except Exception as e:
        raise Exception(f"An error occurred while testing the crew: {e}")
