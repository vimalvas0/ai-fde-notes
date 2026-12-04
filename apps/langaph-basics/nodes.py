from mailbox import Message
from xmlrpc.client import SYSTEM_ERROR

from langchain_core.tools import tool
from dotenv import load_dotenv

from langgraph.graph import MessagesState
from langgraph.prebuilt import ToolNode


from react import llm, tools

load_dotenv()

SYSTEM_MESSAGE="""
You're a helpful assistant that can use the following tools to answer the questions
"""

def run_agent_reasoning(state: MessagesState) -> MessagesState:
  """
  Run the reasoning node
  """
  response = llm.invoke([{"role": "system", "content": SYSTEM_MESSAGE}, *state["messages"]])
  return {"messages": [response]}

tool_node = ToolNode(tools)





