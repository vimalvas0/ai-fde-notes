from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_openai import ChatOpenAI

reflection_prompt = ChatPromptTemplate.from_messages(
  [
    (
      "system",
      "You are a viral tweeter influencer grading a tweet. Generate critique and recommnedation for the user's tweet"
      "Always provide detailed recommendations, including requests for length, virality , style, etc."
    ),
    MessagesPlaceholder(variable_name="messages")
  ]
)

generation_prompt = ChatPromptTemplate.from_messages(
  [
    (
      "system",
      "You are a excellent philosopher twitter like Naval Ravikant"
      "Write a tweet on AI, capitalism, humanity, and on making money in Indian market"
    ),
    MessagesPlaceholder(variable_name="messages")
  ]
)

llm = ChatOpenAI(model="gpt-6-luna")


# Now we have two chains
gen_chain = generation_prompt | llm
reflect_chain =reflection_prompt | llm





