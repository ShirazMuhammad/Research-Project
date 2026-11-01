"""
Simple multi-agent system, built from the single calculator agent (simple_agent.py).

The team
  planner       specialist: turns a word problem into ONE math expression (no tools)
  calculator    specialist: your original ReAct calculator agent
  reviewer      specialist: checks that the answer fits the question
  orchestrator  plain Python (run_team): delegates the work and validates every result

The four multi-agent concepts are marked in the code:
  [SPECIALIZATION]   [COMMUNICATION]   [DELEGATION]   [VALIDATION]

Setup:  pip install ollama        then        ollama pull llama3.2:3b
Run:    python multi_agent_calculator.py
"""
import itertools
import math
import re

import ollama

MODEL = "llama3.2:3b"
MAX_RETRIES = 2       # how many times the team may retry after a failed check
MAX_STEPS = 5         # step limit inside the calculator agent (same idea as your original loop)
TASK_COUNTER = itertools.count(1)
MESSAGE_LOG = []      # every message between agents is stored here


# ---------------------------------------------------------------------------
# 0. The model call: the ONLY place that talks to Ollama. Every agent uses it.
# ---------------------------------------------------------------------------
def ask_llm(history, stop=None):
    options = {"temperature": 0.1}
    if stop:
        options["stop"] = stop
    response = ollama.chat(model=MODEL, messages=history, options=options)
    return response["message"]["content"]


# ---------------------------------------------------------------------------
# 1. The tool (from your original file) + a hard safety check
# ---------------------------------------------------------------------------
SAFE_EXPRESSION = re.compile(r"[0-9+\-*/(). %]+")   # digits, + - * / ( ) . % and spaces only


def is_safe_expression(expression):
    """[VALIDATION - hard] Only plain arithmetic is allowed to reach eval()."""
    return bool(expression) and SAFE_EXPRESSION.fullmatch(expression) is not None


def compute(expression):
    if not is_safe_expression(expression):
        raise ValueError("only numbers and + - * / % ( ) are allowed")
    return eval(expression, {"__builtins__": {}}, {})   # no builtins, so no hidden tricks


def calculator_tool(expression):
    """Your original tool. Errors are returned as text, so the agent can read them."""
    try:
        return f"Observation: The answer is {compute(expression)}"
    except Exception as e:
        return f"Observation: Error in calculation - {e}"


# ---------------------------------------------------------------------------
# 2. [SPECIALIZATION] Each agent = a name + its own system prompt (its own job)
# ---------------------------------------------------------------------------
PLANNER_PROMPT = """You translate a math word problem into ONE math expression.
Rules:
- Reply with exactly one line: Expression: <expression>
- Use only numbers, + - * / ( ) and decimal points.
- Do NOT solve it. Do NOT add any other text.

Example 1
Question: What is 15 add by 5.5?
Expression: 15 + 5.5

Example 2
Question: I buy 3 books at 12 dollars each. How much do I pay?
Expression: 3 * 12
"""

CALCULATOR_PROMPT = """You are a calculator assistant. You receive ONE math expression to calculate.
You have access to one tool:
- calculator[math_expression] (e.g., calculator[5 * 10])

STRICT FORMAT:
Thought: [Your reasoning]
Action: [The tool command] OR "Action: Finished[Answer]" if you have the final answer.
(The Answer must be only the number.)

Example
Task: 5 * 10
Thought: I should use the calculator.
Action: calculator[5 * 10]
Observation: The answer is 50
Thought: I have the answer.
Action: Finished[50]
"""

REVIEWER_PROMPT = """You check an answer to a math question.
You receive: the question, the expression that was used, and the answer.
Reply with exactly one line:
PASS                 if the expression correctly represents the question and the answer matches it
FAIL: <short reason> otherwise

Example
Question: What is 15 add by 5.5?
Expression: 15 + 5.5
Answer: 20.5
PASS
"""


class Agent:
    """A specialist without tools: it only reads a task and replies."""

    def __init__(self, name, system_prompt):
        self.name = name
        self.system_prompt = system_prompt

    def run(self, task):
        # A fresh history for every task keeps each specialist independent.
        history = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": task},   # a message from another agent arrives as a "user" message
        ]
        return ask_llm(history)


class CalculatorAgent(Agent):
    """Your original ReAct loop, turned into a specialist that returns its final answer."""

    def run(self, task):
        history = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": f"Task: {task}"},
        ]
        for step in range(MAX_STEPS):
            # stop=["Observation:"]: the model must wait for the real tool result, not invent one
            reply = ask_llm(history, stop=["Observation:"])
            history.append({"role": "assistant", "content": reply})

            action_lines = [line for line in reply.split("\n") if "Action:" in line]
            if not action_lines:
                history.append({"role": "user", "content": "Observation: Reply in the STRICT FORMAT with an Action line."})
                continue
            action_line = action_lines[0]

            if "Finished[" in action_line:
                return action_line.split("Finished[")[1].split("]")[0]
            elif "calculator[" in action_line:
                expression = action_line.split("calculator[")[1].split("]")[0]
                history.append({"role": "user", "content": calculator_tool(expression)})
            else:
                history.append({"role": "user", "content": "Observation: Tool not found. Use calculator[...] or Finished[...]."})
        return "ERROR: no final answer after the maximum number of steps"


planner = Agent("planner", PLANNER_PROMPT)
calculator = CalculatorAgent("calculator", CALCULATOR_PROMPT)
reviewer = Agent("reviewer", REVIEWER_PROMPT)


# ---------------------------------------------------------------------------
# 3. [COMMUNICATION] Every message has the same fields, and every one is logged
# ---------------------------------------------------------------------------
def send(task_id, sender, receiver, msg_type, content):
    message = {"task_id": task_id, "sender": sender, "receiver": receiver,
               "type": msg_type, "content": content}
    MESSAGE_LOG.append(message)
    shown = content.replace("\n", " | ")
    print(f"  [{len(MESSAGE_LOG)}] {sender} -> {receiver} ({msg_type}): {shown}")
    return message


# ---------------------------------------------------------------------------
# 4. [DELEGATION] Send a task to a specialist, wait for its reply, log both messages
# ---------------------------------------------------------------------------
def delegate(task_id, agent, content):
    send(task_id, "orchestrator", agent.name, "task_request", content)
    reply = agent.run(content)
    send(task_id, agent.name, "orchestrator", "result", reply)
    return reply


# ---------------------------------------------------------------------------
# 5. [VALIDATION] Hard checks (code) first, soft check (another LLM) last
# ---------------------------------------------------------------------------
def parse_expression(planner_reply):
    match = re.search(r"Expression:\s*(.+)", planner_reply)
    return match.group(1).strip().rstrip(".") if match else None   # drop a trailing full stop


def to_number(text):
    match = re.search(r"-?\d+(?:\.\d+)?", text.replace(",", ""))
    return float(match.group()) if match else None


def check_expression(expression):
    """Check 1 (hard): is the planner's output usable and safe? Returns None if OK, else the problem."""
    if expression is None:
        return "no 'Expression:' line found"
    if not is_safe_expression(expression):
        return "the expression contains something other than numbers and + - * / ( )"
    return None


def check_number(expression, agent_answer):
    """Check 2 (hard): does the number the calculator agent wrote match what Python computes?"""
    given = to_number(agent_answer)
    if given is None:
        return f"the calculator agent did not return a number ({agent_answer})"
    try:
        truth = compute(expression)
    except Exception as e:
        return f"the expression cannot be calculated ({e})"
    if not math.isclose(given, truth, rel_tol=1e-9, abs_tol=1e-9):
        return f"the calculator agent said {given} but the real result is {truth}"
    return None


def check_with_reviewer(task_id, question, expression, answer):
    """Check 3 (soft): a reviewer agent judges whether the answer fits the question."""
    content = f"Question: {question}\nExpression: {expression}\nAnswer: {answer}"
    verdict = delegate(task_id, reviewer, content).strip()
    if verdict.upper().startswith("PASS"):
        return None
    return verdict    # anything that is not a clear PASS counts as a failure


def report(check_name, problem):
    print(f"  [check] {check_name}: {'OK' if problem is None else 'FAILED - ' + problem}")
    return problem


def rejection_note(expression, problem):
    return f"\nYour previous expression was '{expression}'. It was rejected: {problem}. Try again."


# ---------------------------------------------------------------------------
# 6. The orchestrator: plain Python that runs the whole team
# ---------------------------------------------------------------------------
def run_team(question):
    task_id = f"task-{next(TASK_COUNTER)}"
    print(f"\n=== {task_id}: {question}")
    feedback = ""
    last_problem = "no attempt finished"

    for attempt in range(1, MAX_RETRIES + 2):        # first try + MAX_RETRIES retries
        print(f"-- attempt {attempt}")
        last_answer = None

        # Step 1 [DELEGATION]: the planner turns the words into an expression
        planner_reply = delegate(task_id, planner, f"Question: {question}{feedback}")
        expression = parse_expression(planner_reply)

        # Check 1 [VALIDATION - hard]
        problem = report("check 1 (is the expression usable and safe?)", check_expression(expression))
        if problem:
            last_problem, feedback = problem, rejection_note(expression, problem)
            continue

        # Step 2 [DELEGATION]: the calculator agent computes it
        answer = delegate(task_id, calculator, expression)

        # Check 2 [VALIDATION - hard]
        problem = report("check 2 (does Python agree with the number?)", check_number(expression, answer))
        if problem:
            last_problem, feedback = problem, rejection_note(expression, problem)
            continue
        last_answer = answer

        # Check 3 [VALIDATION - soft]
        problem = report("check 3 (does the reviewer agree?)",
                         check_with_reviewer(task_id, question, expression, answer))
        if problem:
            last_problem, feedback = problem, rejection_note(expression, problem)
            continue

        print("-- all checks passed")
        return answer

    # Out of retries: be honest about what we have
    if last_answer is not None:
        return f"UNVERIFIED: {last_answer} (the reviewer said: {last_problem})"
    return f"No valid answer after {MAX_RETRIES + 1} attempts (last problem: {last_problem})"


if __name__ == "__main__":
    questions = [
        "What is 15 add by 5.5?",
        "I buy 3 books at 12 dollars each and 2 pens at 1.5 dollars each. How much do I pay?",
    ]
    for q in questions:
        result = run_team(q)
        print(f"\nFINAL ANSWER: {result}")