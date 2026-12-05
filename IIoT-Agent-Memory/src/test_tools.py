import ollama

MODELS = ["qwen3:8b", "llama3.1:8b", "mistral:7b"]

def get_temperature(device: str) -> str:
    """Get the current temperature reading of an industrial device in Celsius."""
    readings = {"pump_1": "84.5", "motor_a": "62.0"}
    return readings.get(device.lower(), "Unknown device")

for model in MODELS:
    print(f"\n--- Testing {model} ---")
    response = ollama.chat(
        model=model,
        messages=[{"role": "user", "content": "What is the current temperature of pump_1?"}],
        tools=[get_temperature],
    )
    print("Tool calls:", response["message"].tool_calls)