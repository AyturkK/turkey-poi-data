import os

import openai

from chat import Chat


if __name__ == "__main__":
    client = openai.OpenAI(
        api_key=os.environ["NVIDIA_API_KEY"],
        base_url="https://integrate.api.nvidia.com/v1",
    )

    chat = Chat(client)
    chat.system_prompt = """Development in progress."""

    chat_response = chat.send_prompt("Merhaba!")
    