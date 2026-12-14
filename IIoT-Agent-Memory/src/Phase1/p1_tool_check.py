import ollama

MODELS = ["qwen3:8b", "llama3.1:8b", "mistral:7b"]

def get_temperature(device: str) -> str:
    """Return the current temperature in Celsius for an industrial device."""
    return f"{device}: 88.4 C (WARNING: above 75.0 C threshold)"

for model in MODELS:
    print(f"\n=== Testing tool call on {model} ===")
    response = ollama.chat(
        model=model,
        messages=[{"role": "user", "content": "Check the current temperature of Pump-01."}],
        tools=[get_temperature],
        options={"temperature": 0},
    )
    tool_calls = response.message.tool_calls or []
    if not tool_calls:
        print("FAIL: Model did not call any tool:", response.message.content)
    else:
        for tc in tool_calls:
            print(f"PASS -> Tool: {tc.function.name} | Args: {tc.function.arguments}")
