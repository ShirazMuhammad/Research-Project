# IIoT-Agent-Memory: Privacy-Preserving Semantic Knowledge Transfer for Agentic IIoT

A research framework for Industrial Internet of Things (IIoT) fault diagnosis using ReAct reasoning-action loops, structured tool calling, local LLMs, and shared semantic memory.

## Overview
- **Agentic Fault Diagnosis:** Autonomous ReAct agents diagnose industrial PLC/sensor anomalies using structured tool-calling schemas (`read_sensor`, `get_alarm_log`, `submit_diagnosis`).
- **Local Open-Weight LLMs:** Runs locally via Ollama (`qwen3:8b`, `llama3.1:8b`, `mistral:7b`) with zero external cloud dependency.
- **Shared Semantic Memory & Sanitization:** Extracts reusable diagnostic trajectories and sanitizes sensitive context before cross-agent knowledge transfer.

## Project Structure
- `src/agent.py` – ReAct agent implementation, prompt orchestration, and tool-calling logic
- `src/simulator.py` – Industrial fault simulation environment and execution loop
- `src/generate_episodes.py` – Synthetic fault episode and scenario generator
- `src/test_tools.py` – Unit tests for sensor and alarm tool schemas
- `config/faults.json` – Industrial fault definitions and threshold parameters
- `docs/maintenance_manual.md` – Domain knowledge base and troubleshooting reference for agents
- `results/` – Benchmark evaluation logs (`gate1_logs.json`, `gate2_logs.json`) across industrial fault scenarios

## Quick Start
1. Create and activate a virtual environment:
   ```bash
   python -m venv .venv
   .venv\Scripts\activate