
from langchain_core.messages import AIMessage
from langgraph.prebuilt import ToolNode
from langgraph.runtime import Runtime

from graph_db.agent.tools import search_customer_offers


# 1. Register the Neo4j tool
tool_node = ToolNode([search_customer_offers])


# 2. Simulate an Agent tool call
tool_call_message = AIMessage(
    content="",
    tool_calls=[
        {
            "name": "search_customer_offers",
            "args": {
                "customer_id": "7892-POOKP",
                "risk_level": "high"
            },
            "id": "call_1",
            "type": "tool_call"
        }
    ]
)


# 3. Execute ToolNode with a Runtime instance
result = tool_node.invoke(
    {"messages": [tool_call_message]},
    runtime=Runtime()
)


# 4. Display the result
print("\n========== LANGGRAPH TOOLNODE RESULT ==========")

for message in result["messages"]:
    print("Tool Name:", message.name)
    print("Tool Output:", message.content)

print("\n========== TEST COMPLETED ==========")
