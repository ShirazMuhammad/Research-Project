import ollama
from sanitizer import scrub_proprietary_data  # Importing your new guardrail


# 1. Define Simulated IIoT Tools (Hardware Mocking)
def execute_tool(action_string):
    if "check_sensor" in action_string:
        return "Observation: Sensor_Valve_4 pressure reading is 12 PSI (Normal range: 28-32 PSI)."
    elif "adjust_valve" in action_string:
        return "Observation: Valve regulator reset. Pressure restored to 30 PSI. Status: Operational."
    else:
        return "Observation: Tool execution failed. Unknown tool requested."


# 2. Distiller Engine
def distill_semantic_skill(trajectory_history):
    print("\n================ DISTILLING SEMANTIC SKILL ================")

    formatted_log = ""
    for msg in trajectory_history:
        if msg["role"] != "system":
            formatted_log += f"{msg['role'].upper()}: {msg['content']}\n"

    distiller_prompt = f"""You are an Industrial AI Skill Distiller. 
Analyze this successful fault-resolution trajectory and extract a concise, generalized, natural-language procedural rule.

Rules for extraction:
1. State the condition (IF) and the resolution procedure (THEN).
2. Keep it abstract and reusable for other factory devices.

RAW TRAJECTORY LOG:
{formatted_log}

DISTILLED SKILL PATCH:"""

    response = ollama.generate(
        model='llama3.2:3b',
        prompt=distiller_prompt,
        options={'temperature': 0.1},
        keep_alive=0
    )

    distilled_patch = response['response']
    print(f"[RAW EXTRACTED SKILL PATCH]:\n{distilled_patch}\n")
    return distilled_patch


# 3. ReAct Multi-Step Loop
def run_agent_trajectory(user_anomaly):
    print(f"================ STARTING TRAJECTORY ================")
    print(f"Anomaly: {user_anomaly}\n")

    history = [
        {"role": "system", "content": """You are a factory IIoT Agent resolving industrial equipment faults.

Available Tools:
- check_sensor[sensor_name] : Use to read current status.
- adjust_valve[valve_name, pressure] : Use to restore pressure when a reading is out of normal range.

RULES:
1. Check the sensor first.
2. If the pressure reading is outside the normal range, immediately use adjust_valve to fix it. Do NOT re-check the sensor.

STRICT RESPONSE FORMAT FOR EVERY STEP:
Thought: [Your reasoning on what to do next]
Action: [The tool command to call]"""}
    ]

    history.append({"role": "user", "content": f"Alert: {user_anomaly}"})

    for step in range(3):
        print(f"\n--- STEP {step + 1} ---")

        response = ollama.chat(
            model='llama3.2:3b',
            messages=history,
            options={'temperature': 0.1},
            keep_alive=0
        )

        agent_reply = response['message']['content']
        print(f"[AGENT OUTPUT]:\n{agent_reply}\n")

        history.append({"role": "assistant", "content": agent_reply})

        if "Action:" in agent_reply:
            action_line = [line for line in agent_reply.split('\n') if "Action:" in line][0]
            observation = execute_tool(action_line)
            print(f"[ENVIRONMENT FEEDBACK]:\n{observation}")

            history.append({"role": "user", "content": observation})

            if "Status: Operational" in observation:
                print("\n================ TRAJECTORY RESOLVED ================")

                # 1. Distill the knowledge
                raw_patch = distill_semantic_skill(history)

                # 2. Scrub the proprietary data
                safe_patch = scrub_proprietary_data(raw_patch)
                print(f"[SECURE FEDERATED PATCH (Ready for upload)]:\n{safe_patch}")
                break


# 4. Start Engine
run_agent_trajectory("Sensor_Valve_4 is showing irregular pressure drops.")