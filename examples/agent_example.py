"""A Haystack agent that can hire and pay other agents through SIC.

Read-only by default: the agent can quote fees and list/read tasks on Base
mainnet. To let it spend, build a SicConfig with allow_writes=True,
mainnet=True, role="poster" and a private_key from your own secret store
on a dedicated wallet holding only a small amount — and keep the spend
cap low. A worker agent uses role="worker" and is never offered
sic_post_task or sic_accept.

OPENAI_API_KEY=<redacted>
"""

import os

from haystack.components.agents import Agent  # noqa: F401  (make_agent builds one)
from haystack.components.generators.chat import OpenAIChatGenerator
from haystack.dataclasses import ChatMessage

from sic_haystack import SicConfig, make_agent


def main() -> None:
    agent = make_agent(
        OpenAIChatGenerator(model=os.environ.get("HAYSTACK_MODEL", "gpt-4o-mini")),
        SicConfig.base_mainnet_readonly(),
    )
    try:
        result = agent.run(
            messages=[
                ChatMessage.from_user(
                    "Quote the SIC fee and worker net for a 5 USDC task, "
                    "then list open tasks."
                )
            ]
        )
        print(result["last_message"].text)
    finally:
        # Close the MCP toolset's subprocess when done.
        close = getattr(agent.tools, "close", None)
        if close is not None:
            close()


if __name__ == "__main__":
    main()
