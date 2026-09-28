import ollama


# 1. The Tool (The action the agent can perform)
def calculator_tool(expression):
    """A simple tool that evaluates a math expression."""
    try:
        # In a real agent, this could be checking a sensor or searching a database.
        # Here, it just does basic math.
        result = eval(expression)
        return f"Observation: The answer is {result}"
    except Exception as e:
        return f"Observation: Error in calculation - {e}"


# 2. The Agent Loop
def run_simple_agent(user_question):
    print(f"User asks: {user_question}\n")

    # We give the agent its instructions and format
    history = [
        {"role": "system", "content": """You are a helpful math assistant.
You have access to one tool:
- calculator[math_expression] (e.g., calculator[5 * 10])

STRICT FORMAT:
Thought: [Your reasoning]
Action: [The tool command] OR "Action: Finished[Answer]" if you have the final answer.
"""}
    ]

    history.append({"role": "user", "content": user_question})

    # The Loop (This is the core of agentic AI)
    for step in range(5):  # Limit to 5 steps so it doesn't run forever
        print(f"--- Iteration {step + 1} ---")

        # Send history to Ollama
        response = ollama.chat(
            model='llama3.2:3b',
            messages=history,
            options={'temperature': 0.1},
            keep_alive=0
        )

        agent_reply = response['message']['content']
        print(f"AI says:\n{agent_reply}\n")
        history.append({"role": "assistant", "content": agent_reply})

        # The Python "Environment" intercepts the action
        if "Action:" in agent_reply:
            # Extract just the action part (e.g., "calculator[15 * 3]")
            action_line = [line for line in agent_reply.split('\n') if "Action:" in line][0]

            # Check if it's done
            if "Finished" in action_line:
                print(">>> Agent has completed the task! <<<")
                break

            # If it wants to use the calculator tool
            elif "calculator[" in action_line:
                # Extract the math part between the brackets
                expression = action_line.split("[")[1].split("]")[0]

                # Run the Python tool
                observation = calculator_tool(expression)
                print(f"Environment Feedback:\n{observation}\n")

                # Add the result back to history so the AI sees it in the next loop!
                history.append({"role": "user", "content": observation})
            else:
                history.append({"role": "user", "content": "Observation: Tool not found."})


# Start the agent
run_simple_agent("What is 15 add by 5.5?")