import ollama


def call_specialized_agent(agent_name, system_prompt, task_content, model='llama3.2:3b'):
    """Core function representing our communication protocol to talk to a specific agent."""
    print(f"\n[{agent_name}] is thinking...")

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": task_content}
    ]

    response = ollama.chat(
        model=model,
        messages=messages,
        options={'temperature': 0.1},
        keep_alive=0
    )

    return response['message']['content']


def run_multi_agent_team(user_question):
    print(f"--- NEW TASK: {user_question} ---")

    # ---------------------------------------------------------
    # AGENT 1: THE RESEARCHER (Specialization & Delegation)
    # ---------------------------------------------------------
    researcher_system = """You are a thorough Technical Researcher. 
Your job is to gather the facts and write a comprehensive first draft answering the user's query. 
Don't worry about formatting perfectly, just get all the accurate details down."""

    researcher_draft = call_specialized_agent(
        agent_name="RESEARCHER AGENT",
        system_prompt=researcher_system,
        task_content=user_question
    )

    print(f"\n>>> RESEARCHER DRAFT <<<\n{researcher_draft}\n")
    print("-" * 50)

    # ---------------------------------------------------------
    # AGENT 2: THE REVIEWER (Validation)
    # ---------------------------------------------------------
    reviewer_system = """You are a strict, senior Technical Editor and Validator.
You will receive a user query and a draft written by a junior researcher.
Your job is to:
1. Verify the draft makes sense.
2. Edit it to be highly professional, concise, and easy to read.
3. Output ONLY the final polished version."""

    # Communication Protocol: We package the query AND the draft together for the reviewer
    validation_payload = f"Original Query: {user_question}\n\nResearcher's Draft:\n{researcher_draft}"

    final_output = call_specialized_agent(
        agent_name="REVIEWER AGENT",
        system_prompt=reviewer_system,
        task_content=validation_payload
    )

    print(f"\n>>> FINAL APPROVED OUTPUT <<<\n{final_output}\n")


if __name__ == "__main__":
    # Test the multi-agent workflow
    run_multi_agent_team("What are the main differences between WiFi 6 and WiFi 7?")