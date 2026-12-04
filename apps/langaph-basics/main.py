from langchain.messages import HumanMessage
from langchain_core.tools import tool
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain_tavily import TavilySearch
from langgraph.graph import END, MessagesState, StateGraph
from langfuse import get_client
from langfuse.langchain import CallbackHandler

from nodes import   run_agent_reasoning, tool_node

from dotenv import load_dotenv

def should_continue(state: MessagesState) -> str:
    if not state["messages"][LAST].tool_calls:
        return END
    return ACT


load_dotenv()

AGENT_REASON="agent_reason"
ACT="act"
LAST=-1

flow = StateGraph(MessagesState)

flow.add_node(AGENT_REASON, run_agent_reasoning)    # A checkpoint
flow.set_entry_point(AGENT_REASON)
flow.add_node(ACT, tool_node)

flow.add_conditional_edges(AGENT_REASON, should_continue, {
    END: END,
    ACT: ACT
})

flow.add_edge(ACT, AGENT_REASON)

app = flow.compile()
app.get_graph().draw_mermaid_png(output_file_path="flow.png")


if __name__ == "__main__":
    print("Hello ReAct LangGraph with Function Calling")
    langfuse_handler = CallbackHandler()  # reads LANGFUSE_* keys from .env
    res = app.invoke(
        {"messages":  [HumanMessage(content="What is the AQI in gurgaon with pincode 122003. How is it compared to in Ghaziabad with pincode 201009")]},
        config={"callbacks": [langfuse_handler]},
    )
    print(res["messages"][LAST].content)
    get_client().flush()  # send buffered traces before the script exits
