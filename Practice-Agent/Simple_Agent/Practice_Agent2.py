import ollama
import re

# ---------- 1. The Tools (real Python, no AI involved) ----------

WEATHER_DATA = {
    "paris": 18,
    "london": 15,
    "tokyo": 22,
    "cairo": 35,
    "new york": 20,
}

def get_weather(city):
    city = city.strip().lower()
    if city in WEATHER_DATA:
        celsius = WEATHER_DATA[city]
        return f"Observation: The temperature in {city.title()} is {celsius}°C."
    return f"Observation: No weather data found for '{city}'."

def convert_temp(celsius_str):
    try:
        celsius = float(celsius_str)
        fahrenheit = celsius * 9 / 5 + 32
        return f"Observation: {celsius}°C is {fahrenheit:.1f}°F."
    except ValueError:
        return f"Observation: Error - '{celsius_str}' is not a valid number."

# The tool registry: maps the NAME the LLM writes -> the real function to run
TOOLS = {
    "get_weather": get_weather,
    "convert_temp": convert_temp,
}

# ---------- 2. The Agent Loop ----------

SYSTEM_PROMPT = """You are a weather assistant.

Tools available:
- get_weather[city] -> gives the current temperature in Celsius for a city
- convert_temp[celsius_value] -> converts a Celsius number to Fahrenheit

STRICT FORMAT, every turn:
Thought: <your reasoning>
Action: <tool_name>[<argument>]

When you have the final answer for the user, instead write:
Thought: <your reasoning>
Action: Finished[<final answer>]
"""

def run_agent(user_question, max_steps=5):
    history = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_question},
    ]

    for step in range(max_steps):
        response = ollama.chat(model="llama3.2:3b", messages=history)
        reply = response["message"]["content"]
        print(f"\n--- Step {step + 1} ---\n{reply}")

        history.append({"role": "assistant", "content": reply})

        match = re.search(r"Action:\s*(\w+)\[(.*?)\]", reply)
        if not match:
            return reply  # model didn't follow the format; just return what it said

        tool_name, argument = match.group(1), match.group(2)

        if tool_name == "Finished":
            return argument  # task complete

        if tool_name in TOOLS:
            observation = TOOLS[tool_name](argument)
        else:
            observation = f"Observation: Unknown tool '{tool_name}'."

        print(observation)
        history.append({"role": "user", "content": observation})

    return "Max steps reached without a final answer."

# ---------- 3. Try it ----------

if __name__ == "__main__":
    question = "What's the weather in Paris, and what is that in Fahrenheit?"
    answer = run_agent(question)
    print("\n=== FINAL ANSWER ===")
    print(answer)