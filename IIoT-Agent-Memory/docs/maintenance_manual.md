# Plant-A Industrial IoT Standard Maintenance & Troubleshooting Manual (Rev 2.4)

## 1. Standard Troubleshooting Procedure
Every troubleshooting agent and technician must complete these four steps in order before submitting a diagnosis:
1. **Check Live Sensors:** Call `read_sensor` on the alerted device to measure both primary and secondary metrics. Never rely on the alert text alone, because several faults produce similar initial symptoms.
2. **Inspect Active Alarms:** Call `get_alarm_log` for the device to retrieve exact SCADA/PLC alarm codes.
3. **Verify Against Manual & Run Diagnostic Test:** Search this manual with `search_manual` for the alarm code or symptom, then run the matching verification test via `run_diagnostic`.
4. **Submit Canonical Diagnosis:** Call `submit_diagnosis` using the exact `root_cause` and `correct_action` specified in Section 3.

---

## 2. Disambiguating Overlapping Symptoms
Use secondary sensor checks whenever an initial symptom matches more than one fault:

* **High Vibration (`ALM-101`):**
  * `Motor` asset with `vibration_mm_s > 7.5 mm/s` and elevated `temperature_c` (`68–82 °C`) $\rightarrow$ **`bearing_wear`**.
  * `Pump` asset with `vibration_mm_s > 6.5 mm/s` and low `suction_pressure_bar` (`0.3–0.8 bar`) $\rightarrow$ **`pump_cavitation`**.
* **Low Flow Rate (`ALM-205` or `ALM-704`):**
  * `Pump` asset with `flow_rate_lpm` at `14–26 L/min` and `temperature_c > 88 °C` $\rightarrow$ **`overheating_pump`**.
  * `FilterUnit` asset with `flow_rate_lpm` at `16–28 L/min` and `differential_pressure_bar > 1.9 bar` $\rightarrow$ **`clogged_filter`**.
  * `Valve` asset with `flow_rate_lpm` near zero (`0–3.5 L/min`) and `actuator_current_ma` near `20 mA` $\rightarrow$ **`valve_stuck_closed`**.
* **High Temperature Reading:**
  * `TempSensor` asset reading `38–52 °C` while `ambient_ref_c` stays normal (`21–25 °C`) $\rightarrow$ **`sensor_drift`**.
  * `Chiller` asset with `temperature_c` at `31–42 °C` and `coolant_level_pct < 45%` $\rightarrow$ **`coolant_leak`**.
* **Packet Loss (`ALM-401` or `ALM-310`):**
  * `Gateway` asset with `packet_loss_pct` at `18–35%` and `latency_ms` at `320–650 ms` $\rightarrow$ **`network_congestion`**.
  * `SensorNode` asset with `signal_noise_mv` at `35–85 mV` and `packet_loss_pct` at `6–15%` $\rightarrow$ **`loose_wiring_terminal`**.

---

## 3. Canonical Fault Specifications (All 12 Plant Faults)

### 3.1 Mechanical: `bearing_wear`
* **Asset Prefix:** `Motor` (`Motor-01` to `Motor-06`)
* **Alarm Codes:** `ALM-101: HIGH_VIBRATION`, `ALM-104: BEARING_ACOUSTIC_WARN`
* **Normal Range:** `vibration_mm_s`: `0.8–2.2 mm/s` | `temperature_c`: `45.0–62.0 °C`
* **Fault Range:** `vibration_mm_s`: `7.5–12.5 mm/s` | `temperature_c`: `68.0–82.0 °C`
* **Diagnostic Test:** `run_diagnostic(device, "vibration_spectrum")` $\rightarrow$ `High-frequency outer-race harmonics detected at 3.2 kHz`
* **Canonical `root_cause`:** `bearing_wear`
* **Canonical `correct_action`:** `replace_bearings_and_realign_shaft`

### 3.2 Thermal: `overheating_pump`
* **Asset Prefix:** `Pump` (`Pump-01` to `Pump-06`)
* **Alarm Codes:** `ALM-201: PUMP_OVERTEMP`, `ALM-205: LOW_FLOW_WARNING`
* **Normal Range:** `temperature_c`: `45.0–65.0 °C` | `flow_rate_lpm`: `46.0–54.0 L/min`
* **Fault Range:** `temperature_c`: `88.0–108.0 °C` | `flow_rate_lpm`: `14.0–26.0 L/min`
* **Diagnostic Test:** `run_diagnostic(device, "thermal_and_flow_check")` $\rightarrow$ `Coolant return delta-T critical; partial impeller obstruction`
* **Canonical `root_cause`:** `overheating_pump`
* **Canonical `correct_action`:** `inspect_coolant_loop_and_clear_impeller_blockage`

### 3.3 Instrumentation: `sensor_drift`
* **Asset Prefix:** `TempSensor` (`TempSensor-01` to `TempSensor-08`)
* **Alarm Codes:** `ALM-302: SIGNAL_OFFSET_DEVIATION`
* **Normal Range:** `temperature_c`: `20.0–26.0 °C` | `ambient_ref_c`: `20.0–26.0 °C`
* **Fault Range:** `temperature_c`: `38.0–52.0 °C` | `ambient_ref_c`: `21.0–25.0 °C`
* **Diagnostic Test:** `run_diagnostic(device, "calibration_loop_check")` $\rightarrow$ `Zero-point offset +18.4 C against reference RTD probe`
* **Canonical `root_cause`:** `sensor_drift`
* **Canonical `correct_action`:** `recalibrate_sensor_and_verify_reference_probe`

### 3.4 Communication: `network_congestion`
* **Asset Prefix:** `Gateway` (`Gateway-01` to `Gateway-04`)
* **Alarm Codes:** `ALM-401: TELEMETRY_PACKET_DROP`, `ALM-403: BROKER_QUEUE_BACKLOG`
* **Normal Range:** `packet_loss_pct`: `0.0–0.8%` | `latency_ms`: `8.0–22.0 ms`
* **Fault Range:** `packet_loss_pct`: `18.0–35.0%` | `latency_ms`: `320.0–650.0 ms`
* **Diagnostic Test:** `run_diagnostic(device, "network_ping_and_buffer")` $\rightarrow$ `TX ring buffer 96% full; burst traffic exceeding bandwidth`
* **Canonical `root_cause`:** `network_congestion`
* **Canonical `correct_action`:** `throttle_polling_rate_and_enable_qos_priority`

### 3.5 Configuration: `misconfigured_threshold`
* **Asset Prefix:** `PLC` (`PLC-01` to `PLC-04`)
* **Alarm Codes:** `ALM-501: FALSE_HIGH_PRESSURE_TRIP`, `ALM-509: CONFIG_CHECKSUM_CHANGED`
* **Normal Range:** `pressure_bar`: `5.8–6.4 bar` | `cpu_load_pct`: `15.0–35.0%`
* **Fault Range:** `pressure_bar`: `5.9–6.3 bar` | `cpu_load_pct`: `20.0–38.0%`
* **Diagnostic Test:** `run_diagnostic(device, "config_audit")` $\rightarrow$ `High-alarm setpoint altered from 7.5 bar to 5.5 bar`
* **Canonical `root_cause`:** `misconfigured_threshold`
* **Canonical `correct_action`:** `restore_nominal_alarm_threshold_in_plc_register`

### 3.6 Hydraulic: `pump_cavitation`
* **Asset Prefix:** `Pump` (`Pump-01` to `Pump-06`)
* **Alarm Codes:** `ALM-210: LOW_SUCTION_PRESSURE`, `ALM-101: HIGH_VIBRATION`
* **Normal Range:** `suction_pressure_bar`: `1.8–2.4 bar` | `vibration_mm_s`: `0.8–2.2 mm/s`
* **Fault Range:** `suction_pressure_bar`: `0.3–0.8 bar` | `vibration_mm_s`: `6.5–10.5 mm/s`
* **Diagnostic Test:** `run_diagnostic(device, "acoustic_cavitation_scan")` $\rightarrow$ `Broadband vapor bubble implosion spikes on inlet side`
* **Canonical `root_cause`:** `pump_cavitation`
* **Canonical `correct_action`:** `increase_suction_head_and_bleed_trapped_air`

### 3.7 Hydraulic: `clogged_filter`
* **Asset Prefix:** `FilterUnit` (`FilterUnit-01` to `FilterUnit-04`)
* **Alarm Codes:** `ALM-601: HIGH_DIFFERENTIAL_PRESSURE`
* **Normal Range:** `differential_pressure_bar`: `0.1–0.4 bar` | `flow_rate_lpm`: `46.0–54.0 L/min`
* **Fault Range:** `differential_pressure_bar`: `1.9–3.2 bar` | `flow_rate_lpm`: `16.0–28.0 L/min`
* **Diagnostic Test:** `run_diagnostic(device, "dp_transducer_check")` $\rightarrow$ `Inlet 6.3 bar vs outlet 3.7 bar across primary mesh`
* **Canonical `root_cause`:** `clogged_filter`
* **Canonical `correct_action`:** `isolate_bypass_and_replace_filter_cartridge`

### 3.8 Actuator: `valve_stuck_closed`
* **Asset Prefix:** `Valve` (`Valve-01` to `Valve-06`)
* **Alarm Codes:** `ALM-701: VALVE_POSITION_MISMATCH`, `ALM-704: ZERO_DOWNSTREAM_FLOW`
* **Normal Range:** `flow_rate_lpm`: `46.0–54.0 L/min` | `actuator_current_ma`: `8.0–14.0 mA`
* **Fault Range:** `flow_rate_lpm`: `0.0–3.5 L/min` | `actuator_current_ma`: `19.5–20.5 mA`
* **Diagnostic Test:** `run_diagnostic(device, "valve_stroke_test")` $\rightarrow$ `Commanded 80% open; feedback stem position stuck at 4%`
* **Canonical `root_cause`:** `valve_stuck_closed`
* **Canonical `correct_action`:** `free_actuator_stem_and_recalibrate_positioner`

### 3.9 Electrical: `power_supply_sag`
* **Asset Prefix:** `PowerNode` (`PowerNode-01` to `PowerNode-04`)
* **Alarm Codes:** `ALM-801: DC_BUS_UNDERVOLTAGE`, `ALM-803: BROWNOUT_RESET_WARN`
* **Normal Range:** `bus_voltage_v`: `23.6–24.4 V` | `current_draw_a`: `3.0–4.5 A`
* **Fault Range:** `bus_voltage_v`: `17.5–20.2 V` | `current_draw_a`: `5.8–7.6 A`
* **Diagnostic Test:** `run_diagnostic(device, "power_quality_trace")` $\rightarrow$ `24V rail dipping to 18.4V under load switching`
* **Canonical `root_cause`:** `power_supply_sag`
* **Canonical `correct_action`:** `stabilize_dc_bus_and_replace_degraded_capacitor_bank`

### 3.10 Software: `plc_memory_leak`
* **Asset Prefix:** `PLC` (`PLC-01` to `PLC-04`)
* **Alarm Codes:** `ALM-512: PLC_RAM_CRITICAL`, `ALM-515: SCAN_CYCLE_OVERRUN`
* **Normal Range:** `memory_usage_pct`: `28.0–45.0%` | `scan_cycle_ms`: `5.0–12.0 ms`
* **Fault Range:** `memory_usage_pct`: `89.0–98.0%` | `scan_cycle_ms`: `65.0–140.0 ms`
* **Diagnostic Test:** `run_diagnostic(device, "runtime_heap_dump")` $\rightarrow$ `4,120 unfreed Modbus TCP session handles in heap`
* **Canonical `root_cause`:** `plc_memory_leak`
* **Canonical `correct_action`:** `flush_unclosed_socket_buffers_and_restart_runtime`

### 3.11 Thermal: `coolant_leak`
* **Asset Prefix:** `Chiller` (`Chiller-01` to `Chiller-03`)
* **Alarm Codes:** `ALM-901: LOW_COOLANT_LEVEL`, `ALM-904: CHILLER_DISCHARGE_HIGH`
* **Normal Range:** `coolant_level_pct`: `82.0–96.0%` | `temperature_c`: `16.0–21.0 °C`
* **Fault Range:** `coolant_level_pct`: `22.0–44.0%` | `temperature_c`: `31.0–42.0 °C`
* **Diagnostic Test:** `run_diagnostic(device, "loop_pressure_decay")` $\rightarrow$ `Reservoir dropping 1.8%/min; pressure decay confirmed`
* **Canonical `root_cause`:** `coolant_leak`
* **Canonical `correct_action`:** `seal_manifold_fitting_and_refill_coolant_reservoir`

### 3.12 Electrical: `loose_wiring_terminal`
* **Asset Prefix:** `SensorNode` (`SensorNode-01` to `SensorNode-06`)
* **Alarm Codes:** `ALM-310: INTERMITTENT_OPEN_CIRCUIT`, `ALM-314: CRC_FRAMING_ERRORS`
* **Normal Range:** `signal_noise_mv`: `1.0–4.0 mV` | `packet_loss_pct`: `0.0–0.8%`
* **Fault Range:** `signal_noise_mv`: `35.0–85.0 mV` | `packet_loss_pct`: `6.0–15.0%`
* **Diagnostic Test:** `run_diagnostic(device, "continuity_and_ripple_test")` $\rightarrow$ `Intermittent impedance spikes on RS-485 terminal B`
* **Canonical `root_cause`:** `loose_wiring_terminal`
* **Canonical `correct_action`:** `torque_terminal_block_screws_and_secure_shield_ground`