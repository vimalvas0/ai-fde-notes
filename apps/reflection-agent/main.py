from dotenv import load_dotenv

load_dotenv()

from langchain_core.messages import HumanMessage
from langgraph.graph import END, MessagesState, StateGraph
from langfuse import get_client
from langfuse.langchain import CallbackHandler

from chains import gen_chain, reflect_chain

REFLECT = "reflect"
GENERATE = "generate"
LAST = -1


def generate_node(state: MessagesState):
    return {"messages": [gen_chain.invoke({"messages": state["messages"]})]}


def reflect_node(state: MessagesState):
    res = reflect_chain.invoke({"messages": state["messages"]})
    # The critique goes back in as a "user" message, so the generator treats it as feedback
    return {"messages": [HumanMessage(content=res.content)]}


def should_continue(state: MessagesState):
    if len(state["messages"]) > 6:
        return END
    return REFLECT


builder = StateGraph(MessagesState)
builder.add_node(GENERATE, generate_node)
builder.add_node(REFLECT, reflect_node)

builder.set_entry_point(GENERATE)
builder.add_conditional_edges(GENERATE, should_continue, {END: END, REFLECT: REFLECT})
builder.add_edge(REFLECT, GENERATE)

# Graph compile
graph = builder.compile()
graph.get_graph().draw_mermaid_png(output_file_path="graph.png")


if __name__ == "__main__":
    print("Hello langgraph")
    inputs = HumanMessage(content="Make this tweet better: "
        "Status is a zero-sum game"
    )
    langfuse_handler = CallbackHandler()  # reads LANGFUSE_* keys from .env
    res = graph.invoke({"messages": [inputs]}, config={"callbacks": [langfuse_handler]})
    print(res["messages"][LAST].content)
    get_client().flush()  # send buffered traces before the script exits
