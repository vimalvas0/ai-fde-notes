from dotenv import load_dotenv
load_dotenv()

from langchain_ollama import ChatOllama
from langchain.tools import tool
from langchain.messages import HumanMessage, SystemMessage, ToolMessage
from langsmith import traceable

MAX_ITERATIONS = 10
MODEL = "mimo-v2.6:9b"

@tool
def get_product_price(product: str) -> float:
  """Lookup the price of a product in the catalog"""
  print(f" >> Executing get_product_price(product='{product}')")
  prices = {"laptop": 341.99, "phone": 99.99}
  return prices.get(product, 0)

@tool
def apply_discount(price: float, discount_tier: str) -> float:
  """This applies the discount tier to a price returning final price"""
  discount_percentage = 0
  if discount_tier == "BRONZE":
    discount_percentage = 5
  elif discount_tier == "SILVER":
    discount_percentage = 10
  elif discount_tier == "GOLD":
    discount_percentage = 20

  return price * (1 - (discount_percentage / 100))


# This is example of ReAct loop.
@traceable(name="Langchain Agent Loop")
def run_agent(question: str):
  tools = [get_product_price, apply_discount]
  tools_dict = {t.name: t for t in tools}

  llm = ChatOllama(model=MODEL, temperature=0)
  llm_with_tools = llm.bind_tools(tools)

  print(f"Question: {question}")
  print("=" * 60)

  messages = [
    SystemMessage(
      content=(
        "You are a helpful shopping assistant."
        "You have access to a product catalog tool"
        "and a discount toool. \n\n"
        "1. NEVER guess or assume any product price."
        "You MUST call get_product_price first to get the real price.\n"
        "2. Only call apply_discoutn AFTER you have received"
        "a price from get_product_price. Pass the exact price"
        "returned by get_product_price - do NOT pass a made-up number. \n"
        "3. NEVER calculate the discounted price using maths."
        "ONLY USE apply_discount to achive the price"
        "4. DO NOT REVEAL discount tiers to customer in any way."
      )
    ),
    HumanMessage(content=question)
  ]

  for iteration in range(1, MAX_ITERATIONS+1):
    print(f"\n ---- Iteration {iteration} ---- \n")

    ai_message = llm_with_tools.invoke(messages)
    tool_calls = ai_message.tool_calls

    if not tool_calls:
      print(f"\nFinal Answer: {ai_message}")
      return ai_message.content


    tool_call = tool_calls[0]
    tool_name = tool_call.get("name")
    tool_args = tool_call.get("args")
    tool_call_id = tool_call.get("id")

    print(f" [Tool Selected] {tool_name} with args: {tool_args}")

    tool_to_use = tools_dict.get(tool_name)
    if tool_to_use is None:
      raise ValueError(f"Tool {tool_name} not found")

    observation = tool_to_use.invoke(tool_args)

    print(f"[Tool Result] {observation}")

    messages.append(ai_message)
    messages.append(
      ToolMessage(content=observation, tool_call_id=tool_call_id)
    )

  print("[ERROR] Iterations maxed out")




if __name__ == "__main__":
  print("Hello Langchain")
  run_agent("What is the price of laptop?")
