import re
import ollama

# ==================================================
# 1. MODEL CONFIGURATION
# ==================================================

MODEL = "llama3.2:3b"


# ==================================================
# 2. TOOLS: NORMAL PYTHON FUNCTIONS, NO AI
# ==================================================

WEATHER_DATA = {
    "paris": 18,
    "london": 15,
    "tokyo": 22,
    "cairo": 35
}


def get_weather(city):
    celsius = WEATHER_DATA.get(city.strip().lower())

    if celsius is None:
        return f"Observation: No data for '{city}'."

    return f"Observation: {celsius}"


def convert_temp(celsius):
    try:
        fahrenheit = float(celsius) * 9 / 5 + 32
        return f"Observation: {fahrenheit:.1f}"
    except (ValueError, TypeError):
        return f"Observation: '{celsius}' is not a number."


# ==================================================
# 3. SPECIALIZATION: EACH AGENT HAS ITS OWN ROLE
# ==================================================

WEATHER_PROMPT = """
You are the weather agent.
Your job is to look up temperatures in Celsius.

Tool available:
get_weather[city]

Reply in this exact format:
Thought: Briefly explain your next step.
Action: get_weather[city]

After receiving an Observation, copy the number from the Observation into Finished.
Example: if the Observation is "Observation: 18", reply:
Thought: The temperature is 18.
Action: Finished[18]

Use only the provided tool to look up temperatures.
"""

CONVERTER_PROMPT = """
You are the converter agent.
Your job is to convert Celsius to Fahrenheit.

Tool available:
convert_temp[number]

Reply in this exact format:
Thought: Briefly explain your next step.
Action: convert_temp[number]

After receiving an Observation, copy the number from the Observation into Finished.
Example: if the Observation is "Observation: 64.4", reply:
Thought: The conversion result is 64.4.
Action: Finished[64.4]

Use only the provided tool for conversion.
"""

VALIDATOR_PROMPT = """
You are the validator agent.
You receive a question, the evidence produced by the tools, and a final answer.
Judge ONLY from the evidence. Do not use your own knowledge about the weather.
The evidence is correct by definition.

Reply with VALID or INVALID followed by a short reason.
VALID means: the final answer matches the evidence and answers the question.
"""


# ==================================================
# 4. LLM HELPER
# ==================================================

def ask_once(system_prompt, text):
    response = ollama.chat(
        model=MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": text}
        ],
        options={"temperature": 0}
    )

    return response["message"]["content"].strip()


# ==================================================
# 5. AGENT LOOP: MODEL REQUESTS TOOLS, PYTHON RUNS THEM
# ==================================================

def run_agent(name, system_prompt, tools, task, max_steps=4):
    history = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": task}
    ]

    for step in range(max_steps):
        response = ollama.chat(
            model=MODEL,
            messages=history,
            options={"temperature": 0}
        )

        reply = response["message"]["content"].strip()

        print(f"\n[{name} | Step {step + 1}]")
        print(reply)
        history.append({
            "role": "assistant",
            "content": reply
        })

        match = re.search(
            r"Action:\s*(\w+)\[(.*?)\]",
            reply,
            re.DOTALL
        )

        if not match:
            print(f"[{name}] No valid action found.")
            return None

        tool_name = match.group(1)
        argument = match.group(2).strip()

        if tool_name == "Finished":
            return argument

        if tool_name in tools:
            observation = tools[tool_name](argument)
        else:
            observation = f"Observation: Unknown tool '{tool_name}'."

        print(f"[{name} -> Tool] {observation}")

        history.append({
            "role": "user",
            "content": observation
        })

    print(f"[{name}] Maximum steps reached.")
    return None


# ==================================================
# 6. COMMUNICATION AND TASK DELEGATION
# ==================================================

def delegate(log, receiver, prompt, tools, task):
    message = {
        "from": "orchestrator",
        "to": receiver,
        "task": task,
        "result": None,
        "status": "submitted"
    }

    print(f"\n>>> Orchestrator -> {receiver}")
    print(f"Task: {task}")

    result = run_agent(
        receiver,
        prompt,
        tools,
        task
    )

    message["result"] = result
    message["status"] = (
        "completed" if result is not None else "failed"
    )

    log.append(message)

    return result


def delegate_checked(log, receiver, prompt, tools, task, check, max_attempts=3):
    """Delegate, validate the result, and retry with feedback if it is rejected."""
    current_task = task

    for attempt in range(1, max_attempts + 1):
        result = delegate(log, receiver, prompt, tools, current_task)

        if check(result):
            return result

        print(f"[check] Attempt {attempt} rejected: {result}")
        current_task = (
            f"{task} Your previous answer '{result}' was rejected. "
            "Copy the number from the Observation exactly."
        )

    return None


# ==================================================
# 7. VALIDATION USING PYTHON
# ==================================================

def check_celsius(value):
    try:
        return -60 <= float(value) <= 60
    except (TypeError, ValueError):
        return False


def check_fahrenheit(celsius, fahrenheit):
    try:
        expected = float(celsius) * 9 / 5 + 32
        actual = float(fahrenheit)

        return abs(actual - expected) < 0.2
    except (TypeError, ValueError):
        return False


# ==================================================
# 8. ORCHESTRATOR: MANAGES THE MULTI-AGENT WORKFLOW
# ==================================================

def run_team(question, city):
    log = []

    # Step 1: Delegate temperature lookup.
    celsius = delegate_checked(
        log,
        "weather_agent",
        WEATHER_PROMPT,
        {"get_weather": get_weather},
        f"Find the temperature of {city} in Celsius.",
        check_celsius
    )

    if celsius is None:
        print("\nSTOPPED: weather_agent could not give a valid temperature.")
        return

    # Step 2: Delegate temperature conversion.
    fahrenheit = delegate_checked(
        log,
        "converter_agent",
        CONVERTER_PROMPT,
        {"convert_temp": convert_temp},
        f"Convert {celsius} degrees Celsius to Fahrenheit.",
        lambda value: check_fahrenheit(celsius, value)
    )

    if fahrenheit is None:
        print("\nSTOPPED: converter_agent could not give a correct conversion.")
        return

    # Step 3: Ask the validator agent, and GIVE IT THE EVIDENCE.
    evidence = (
        f"get_weather[{city}] returned {celsius}\n"
        f"convert_temp[{celsius}] returned {fahrenheit}"
    )
    opinion = ask_once(
        VALIDATOR_PROMPT,
        f"Question: {question}\n"
        f"Evidence:\n{evidence}\n"
        f"Final answer: {city} is {celsius} Celsius = {fahrenheit} Fahrenheit"
    )
    print(f"\n[validator_agent] {opinion}")

    verified = not opinion.upper().startswith("INVALID")
    log.append({"from": "validator_agent", "to": "orchestrator",
                "result": opinion, "status": "valid" if verified else "invalid"})

    # Step 4: Final answer. Python already checked the numbers, so the validator is advisory.
    if not verified:
        print("NOTE: validator disagreed, but the Python checks passed. Showing the answer as UNVERIFIED.")

    print(
        f"\nFINAL ANSWER ({'verified' if verified else 'unverified'}): "
        f"{city.title()} is {celsius}°C = {float(fahrenheit):.1f}°F"
    )

    # Step 5: Display the message log.
    print("\n=== MESSAGE LOG ===")

    for message in log:
        print(message)


# ==================================================
# 9. PROGRAM ENTRY POINT
# ==================================================

if __name__ == "__main__":
    run_team(
        "What is the temperature in Paris in Fahrenheit?",
        "Paris"
    )