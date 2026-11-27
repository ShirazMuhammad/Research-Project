"""
Tiny Multi-Agent System (MAS) with 2 agents to demonstrate MAS architecture:

  Agent 1  manager        Delegates the task, validates the result, writes the final answer
  Agent 2  weather_agent  Specialist equipped with one tool (get_weather)

The four architectural pillars are marked in the code:
  [1 SPECIALIZATION]   [2 PROTOCOL]   [3 DELEGATION]   [4 VALIDATION]

Memory layers:
  Short-term = The conversation history list inside each agent (cleared after each task)
  Long-term  = memory.json saved in the same folder as this script (persists across runs)

Setup:  pip install ollama        and        ollama pull llama3.2:3b
Run:    python mini.py
"""
import json
import os
import re

import ollama

# ---------------------------------------------------------------------------
# Configuration & Constants
# ---------------------------------------------------------------------------
MODEL = "llama3.2:3b"

# Anchor memory.json to the exact folder where mini.py is located
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MEMORY_FILE = os.path.join(BASE_DIR, "memory.json")

# Demo dataset for offline tool lookups
WEATHER_DATA = {"paris": 18, "london": 15, "tokyo": 22, "cairo": 35}
LOG = []  # Stores a chronological trace of all inter-agent messages


# ---------------------------------------------------------------------------
# Tool Function: Plain deterministic Python (no LLM involved)
# ---------------------------------------------------------------------------
def get_weather(city):
    """Look up the temperature for a given city from the local dictionary."""
    value = WEATHER_DATA.get(city.strip().lower())
    return str(value) if value is not None else f"No data for {city}"


# ---------------------------------------------------------------------------
# [2 PROTOCOL] Standardized message envelope for all agent communication
#   Fields: task_id, sender, receiver, type, content
#   Types:  task_request  (manager -> specialist: assign job)
#           result/error  (specialist -> manager: return output or failure)
#           feedback      (manager -> specialist: request retry after failed validation)
# ---------------------------------------------------------------------------
def send(task_id, sender, receiver, msg_type, content):
    """Construct, log, and print a structured message between two agents."""
    message = {
        "task_id": task_id,
        "sender": sender,
        "receiver": receiver,
        "type": msg_type,
        "content": content,
    }
    LOG.append(message)
    print(f"[{len(LOG)}] {sender} -> {receiver} ({msg_type}): {content.replace(chr(10), ' | ')}")
    return message


# ---------------------------------------------------------------------------
# [1 SPECIALIZATION] Role-specific system prompts & tool bindings
# ---------------------------------------------------------------------------
WEATHER_PROMPT = """You are the weather specialist. You have one tool: get_weather[city].
Reply in exactly this format:
Thought: <short reasoning>
Action: get_weather[city]

After you get the Observation, copy ONLY the number from it.
Example: if the Observation is "7", reply:
Thought: I have the temperature.
Action: Finished[7]
"""

MANAGER_PROMPT = """You are the manager. You receive a question and a verified temperature in Celsius.
Answer in ONE short sentence that uses that number.
Reply in exactly this format:
Thought: <short reasoning>
Action: Finished[<your sentence>]
"""


class Agent:
    """Represents an autonomous agent with a name, system prompt, and optional tools."""

    def __init__(self, name, system_prompt, tools=None):
        self.name = name
        self.system_prompt = system_prompt
        self.tools = tools or {}

    def handle(self, message):
        """Process an incoming message using a bounded ReAct loop and return a reply envelope."""
        # SHORT-TERM MEMORY: Local to this single task execution
        history = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": message["content"]},
        ]

        # Step guard (max 4 iterations) prevents infinite reasoning loops
        for _ in range(4):
            response = ollama.chat(model=MODEL, messages=history, options={"temperature": 0})
            reply = response["message"]["content"]
            history.append({"role": "assistant", "content": reply})

            # Parse "Action: tool_name[argument]" (re.DOTALL allows multi-line answers)
            match = re.search(r"Action:\s*(\w+)\[(.*?)\]", reply, re.DOTALL)
            if match is None:
                # Fallback: if a tool-less agent (manager) writes a direct sentence without Finished[...]
                if not self.tools:
                    clean_reply = re.sub(r"Thought:.*?\n", "", reply).strip()
                    if clean_reply:
                        return send(message["task_id"], self.name, message["sender"], "result", clean_reply)
                break

            name, argument = match.groups()

            # Stop condition when the agent signals completion
            if name == "Finished":
                return send(message["task_id"], self.name, message["sender"], "result", argument.strip())

            # Execute the requested tool and append the Observation to short-term memory
            tool = self.tools.get(name)
            observation = tool(argument) if tool else f"Unknown tool {name}"
            history.append({"role": "user", "content": f"Observation: {observation}"})

        return send(message["task_id"], self.name, message["sender"], "error", "no result")


# ---------------------------------------------------------------------------
# LONG-TERM MEMORY: Persistent JSON storage on disk across runs
# ---------------------------------------------------------------------------
def load_memory():
    """Load previously verified facts from memory.json if it exists."""
    if os.path.exists(MEMORY_FILE):
        with open(MEMORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_memory(memory):
    """Write updated verified facts to memory.json and print its exact path."""
    with open(MEMORY_FILE, "w", encoding="utf-8") as f:
        json.dump(memory, f, indent=2)
    print(f"Memory saved to: {MEMORY_FILE}")


# ---------------------------------------------------------------------------
# [4 VALIDATION] Deterministic Python guardrails against LLM hallucinations
# ---------------------------------------------------------------------------
def temperature_is_valid(text):
    """Check 1: Ensure the specialist's output is a valid number between -60 and 60."""
    try:
        return -60 <= float(text) <= 60
    except ValueError:
        return False


# ---------------------------------------------------------------------------
# Orchestration: The Manager coordinates the full team workflow
# ---------------------------------------------------------------------------
def run_team(question, city):
    """Execute delegation, validation, answer synthesis, and long-term memory update."""
    task_id = "task-1"
    key = city.strip().lower()
    memory = load_memory()  # Load long-term memory from earlier runs

    # Instantiate specialized agents
    weather_agent = Agent("weather_agent", WEATHER_PROMPT, {"get_weather": get_weather})
    manager = Agent("manager", MANAGER_PROMPT)

    # [3 DELEGATION] Manager assigns the lookup subtask to the weather specialist
    task = f"Find the temperature of {city} in Celsius."
    request = send(task_id, "manager", "weather_agent", "task_request", task)

    # Allow 1 initial attempt + 1 retry if validation fails
    temperature = None
    for _ in range(2):
        result = weather_agent.handle(request)

        # [4 VALIDATION] Verify the specialist's output before accepting it
        if temperature_is_valid(result["content"]):
            temperature = result["content"]
            break

        print(f"    check failed: '{result['content']}' is not a valid temperature")
        request = send(
            task_id,
            "manager",
            "weather_agent",
            "feedback",
            f"Your result '{result['content']}' was rejected. {task}",
        )

    if temperature is None:
        print("STOPPED: no valid temperature from the specialist")
        return None

    # Synthesize final answer using both the new verified reading and any past memory
    note = f" Last time {city} was {memory[key]} Celsius." if key in memory else ""
    final_request = send(
        task_id,
        "user",
        "manager",
        "task_request",
        f"Question: {question}\nVerified temperature: {temperature} Celsius.{note}",
    )
    answer = manager.handle(final_request)["content"]

    # [4 VALIDATION] Check 2: Confirm the verified number appears in the final sentence
    verified = temperature in answer
    if verified:
        memory[key] = temperature  # Persist only validated facts to long-term memory
        save_memory(memory)

    print(f"\nFINAL ANSWER ({'verified' if verified else 'NOT verified'}): {answer}")
    return answer


if __name__ == "__main__":
    run_team("What is the temperature in Paris?", "Paris")