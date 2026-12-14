# IIoT Plant Operations & Maintenance Manual
**Document ID:** `SOP-IIOT-2026-REV4`  
**Scope:** Automated Diagnostic Procedures, Alarm Triage, Sensor Signatures, and Corrective Actions for Industrial Assets  
**Target Assets:** Motors, Centrifugal Pumps, Chillers, Hydraulic Filter Units, Actuated Control Valves, PLCs, Edge Gateways, Sensor Nodes, Temperature Transmitters, and 24V DC Power Distribution Nodes  

---

## 1. Document Purpose, Safety Protocols, and Diagnostic Workflow

### 1.1 Operational Purpose
This manual defines the standardized troubleshooting and corrective maintenance procedures for twelve recurring fault modes observed across the facility's Industrial Internet of Things (IIoT) telemetry network. Field engineers, reliability technicians, and automated diagnostic agents must follow these procedures to isolate root causes from multivariate sensor trends, alarm logs, and active diagnostic probes before executing remediation.

### 1.2 General Safety & Lockout/Tagout (LOTO) Requirements
1. **Electrical Isolation:** Before inspecting 24V DC power buses, RS-485 terminal strips, or PLC enclosures, verify zero-energy state using a calibrated CAT III multimeter and apply Lockout/Tagout (LOTO) tags at the upstream breaker.
2. **Mechanical & Rotating Equipment:** Never inspect motor bearings, couplings, or pump impellers while the drive VFD is energized. Allow rotating assemblies to come to a complete mechanical stop.
3. **Pressurized Hydraulic & Thermal Loops:** Isolate upstream and downstream block valves and bleed residual line pressure before opening filter housings, valve bonnets, or chiller coolant manifolds. Wear thermal PPE when servicing assets operating above $60^\circ\text{C}$.
4. **Control Logic & Firmware Changes:** Record existing PLC register values and configuration checksums prior to modifying alarm thresholds or flushing runtime socket buffers.

### 1.3 Standard Four-Step Diagnostic Triage Workflow
Every anomalous telemetry alert must be evaluated through four sequential verification stages:
1. **Primary & Secondary Alarm Correlation:** Identify the initial `CRITICAL` alarm code (`ALM-xxx`) and any secondary `WARNING` escalation that occurs within the 10–15 minute observation window.
2. **Multivariate Trend Analysis:** Inspect the 35-minute time-series window across paired physical sensors (e.g., vibration vs. temperature, differential pressure vs. flow rate, bus voltage vs. current draw) to distinguish gradual degradation from step-change mechanical jams.
3. **Active Diagnostic Probe Execution:** Run the subsystem-specific non-invasive diagnostic probe (e.g., spectrum scan, loop pressure decay, heap dump, configuration audit) to confirm physical or logical fault signatures.
4. **Canonical Corrective Action:** Apply the prescribed remediation procedure and verify return to nominal operating thresholds across at least three consecutive polling intervals.

---

## 2. Subsystem Asset Architecture & Nominal Operating Baselines

| Subsystem Category | Asset Family Naming | Primary Monitored Telemetry | Nominal Operating Envelope |
| :--- | :--- | :--- | :--- |
| **Mechanical** | `Motor-Axx` to `Motor-Dxx` | RMS Vibration ($\text{mm/s}$), Housing Temp ($^\circ\text{C}$) | Vibration $< 2.5\ \text{mm/s}$; Temp $45^\circ\text{C}\text{--}60^\circ\text{C}$ |
| **Thermal (Pumping)** | `Pump-Axx` to `Pump-Dxx` | Discharge Temp ($^\circ\text{C}$), Flow Rate ($\text{L/min}$) | Temp $48^\circ\text{C}\text{--}60^\circ\text{C}$; Flow $45\text{--}55\ \text{L/min}$ |
| **Thermal (Cooling)** | `Chiller-Axx` to `Chiller-Dxx` | Coolant Level ($\%$), Discharge Temp ($^\circ\text{C}$) | Level $85\%\text{--}95\%$; Temp $16^\circ\text{C}\text{--}21^\circ\text{C}$ |
| **Hydraulic (Filtration)** | `FilterUnit-Axx` to `FilterUnit-Dxx` | Differential Pressure ($\text{bar}$), Flow Rate ($\text{L/min}$) | $\Delta P < 0.35\ \text{bar}$; Flow $48\text{--}53\ \text{L/min}$ |
| **Hydraulic (Suction)** | `Pump-Axx` to `Pump-Dxx` | Suction Pressure ($\text{bar}$), Vibration ($\text{mm/s}$) | Suction $1.9\text{--}2.3\ \text{bar}$; Vibration $< 1.5\ \text{mm/s}$ |
| **Actuator** | `Valve-Axx` to `Valve-Dxx` | Downstream Flow ($\text{L/min}$), Actuator Current ($\text{mA}$) | Flow $46\text{--}55\ \text{L/min}$; Current $7.8\text{--}12.5\ \text{mA}$ |
| **Electrical (Power)** | `PowerNode-Axx` to `PowerNode-Dxx` | DC Bus Voltage ($\text{V}$), Current Draw ($\text{A}$) | Voltage $23.8\text{--}24.4\ \text{V}$; Current $3.1\text{--}4.5\ \text{A}$ |
| **Electrical (Field Bus)** | `SensorNode-Axx` to `SensorNode-Dxx` | Signal Noise ($\text{mV}$), Packet Loss ($\%$) | Noise $< 6.0\ \text{mV}$; Packet Loss $< 0.8\%$ |
| **Instrumentation** | `TempSensor-Axx` to `TempSensor-Dxx` | Measured Temp ($^\circ\text{C}$), Ambient Ref ($^\circ\text{C}$) | $|\text{Measured} - \text{Ambient}| \le 2.5^\circ\text{C}$ |
| **Communication** | `Gateway-Axx` to `Gateway-Dxx` | Packet Loss ($\%$), Round-Trip Latency ($\text{ms}$) | Packet Loss $< 0.5\%$; Latency $< 30\ \text{ms}$ |
| **Configuration** | `PLC-Axx` to `PLC-Dxx` | Line Pressure ($\text{bar}$), CPU Load ($\%$) | Pressure $5.8\text{--}6.35\ \text{bar}$; CPU Load $< 30\%$ |
| **Software / Runtime** | `PLC-Axx` to `PLC-Dxx` | Heap Memory Usage ($\%$), Scan Cycle ($\text{ms}$) | Memory $30\%\text{--}44\%$; Scan Cycle $< 10\ \text{ms}$ |

---

## 3. Master Fault Reference Matrix

| Fault Root Cause | Category | Primary Critical Alarm | Secondary Warning Alarm | Diagnostic Probe | Canonical Corrective Action |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `bearing_wear` | `mechanical` | `ALM-101: HIGH_VIBRATION` | `ALM-104: BEARING_ACOUSTIC_WARN` | `vibration_spectrum` | `replace_bearings_and_realign_shaft` |
| `overheating_pump` | `thermal` | `ALM-201: PUMP_OVERTEMP` | `ALM-205: LOW_FLOW_WARNING` | `thermal_and_flow_check` | `inspect_coolant_loop_and_clear_impeller_blockage` |
| `pump_cavitation` | `hydraulic` | `ALM-210: LOW_SUCTION_PRESSURE` | `ALM-101: HIGH_VIBRATION` | `acoustic_cavitation_scan` | `increase_suction_head_and_bleed_trapped_air` |
| `sensor_drift` | `instrumentation` | `ALM-302: SIGNAL_OFFSET_DEVIATION` | *None* | `calibration_loop_check` | `recalibrate_sensor_and_verify_reference_probe` |
| `loose_wiring_terminal` | `electrical` | `ALM-310: INTERMITTENT_OPEN_CIRCUIT` | `ALM-314: CRC_FRAMING_ERRORS` | `continuity_and_ripple_test` | `torque_terminal_block_screws_and_secure_shield_ground` |
| `network_congestion` | `communication` | `ALM-401: TELEMETRY_PACKET_DROP` | `ALM-403: BROKER_QUEUE_BACKLOG` | `network_ping_and_buffer` | `throttle_polling_rate_and_enable_qos_priority` |
| `misconfigured_threshold` | `configuration` | `ALM-501: FALSE_HIGH_PRESSURE_TRIP` | `ALM-509: CONFIG_CHECKSUM_CHANGED` | `config_audit` | `restore_nominal_alarm_threshold_in_plc_register` |
| `plc_memory_leak` | `software` | `ALM-512: PLC_RAM_CRITICAL` | `ALM-515: SCAN_CYCLE_OVERRUN` | `runtime_heap_dump` | `flush_unclosed_socket_buffers_and_restart_runtime` |
| `clogged_filter` | `hydraulic` | `ALM-601: HIGH_DIFFERENTIAL_PRESSURE` | *None* | `dp_transducer_check` | `isolate_bypass_and_replace_filter_cartridge` |
| `valve_stuck_closed` | `actuator` | `ALM-701: VALVE_POSITION_MISMATCH` | `ALM-704: ZERO_DOWNSTREAM_FLOW` | `valve_stroke_test` | `free_actuator_stem_and_recalibrate_positioner` |
| `power_supply_sag` | `electrical` | `ALM-801: DC_BUS_UNDERVOLTAGE` | `ALM-803: BROWNOUT_RESET_WARN` | `power_quality_trace` | `stabilize_dc_bus_and_replace_degraded_capacitor_bank` |
| `coolant_leak` | `thermal` | `ALM-901: LOW_COOLANT_LEVEL` | `ALM-904: CHILLER_DISCHARGE_HIGH` | `loop_pressure_decay` | `seal_manifold_fitting_and_refill_coolant_reservoir` |

---

## 4. Detailed Standard Operating Procedures (SOPs) by Fault Mode

---

### SOP-01: Rolling-Element Bearing Wear (`bearing_wear`)
* **Subsystem Category:** Mechanical (`Motor-*`)
* **Alarm Signature:**
  * **Primary (`CRITICAL`):** `ALM-101: HIGH_VIBRATION`
  * **Secondary (`WARNING`):** `ALM-104: BEARING_ACOUSTIC_WARN`

#### 4.1 Physical Mechanism & Telemetry Signature
Progressive spalling, lubrication breakdown, or raceway fatigue in drive-end and non-drive-end motor bearings generates broadband mechanical vibration accompanied by frictional heating. Over a 35-minute trend window:
* `vibration_mm_s` climbs monotonically from nominal ($1.1\text{--}2.0\ \text{mm/s}$) to critical levels ($9.2\text{--}12.0\ \text{mm/s}$), crossing the $5.5\ \text{mm/s}$ alarm threshold mid-window.
* `temperature_c` rises steadily by approximately $15^\circ\text{C}\text{--}33^\circ\text{C}$, reaching $75.4^\circ\text{C}\text{--}80.5^\circ\text{C}$.

#### 4.2 Differential Diagnosis
* Distinguish from **`pump_cavitation`**: In `bearing_wear`, vibration rises alongside housing `temperature_c` on a `Motor-*` asset and triggers `ALM-104: BEARING_ACOUSTIC_WARN`. In `pump_cavitation`, vibration is driven by falling `suction_pressure_bar` on a `Pump-*` asset without bearing acoustic harmonics.

#### 4.3 Diagnostic Probe Verification
* **Probe:** `vibration_spectrum`
* **Expected Fault Result:** `"High-frequency outer-race harmonics detected at 3.2 kHz"` (Ball Pass Frequency Outer race, BPFO energy spike).

#### 4.4 Step-by-Step Corrective Procedure
1. Command an orderly VFD ramp-down and apply electrical LOTO to the affected `Motor-*` feeder.
2. Decouple the motor shaft from the driven load and remove the end-bell bearing housings.
3. Extract worn rolling-element bearings using an induction heater and hydraulic puller; inspect journal surfaces for scoring.
4. Install matched replacement bearings packed with synthetic polyurea grease, reassemble end bells, and perform laser shaft alignment within $0.05\ \text{mm}$ angular/parallel tolerance.
5. **Canonical Corrective Action Token:** `replace_bearings_and_realign_shaft`

---

### SOP-02: Centrifugal Pump Overheating (`overheating_pump`)
* **Subsystem Category:** Thermal (`Pump-*`)
* **Alarm Signature:**
  * **Primary (`CRITICAL`):** `ALM-201: PUMP_OVERTEMP`
  * **Secondary (`WARNING`):** `ALM-205: LOW_FLOW_WARNING`

#### 4.5 Physical Mechanism & Telemetry Signature
Partial debris obstruction inside the pump volute or impeller vanes combined with degraded cooling jacket circulation reduces hydraulic throughput while converting shaft horsepower directly into fluid and casing heat. Over a 35-minute observation window:
* `temperature_c` either ramps steadily from $\sim 48^\circ\text{C}\text{--}59^\circ\text{C}$ up to $98.5^\circ\text{C}\text{--}102.5^\circ\text{C}$, or exhibits a sharp thermal jump from $\sim 56^\circ\text{C}$ to $100^\circ\text{C}$ when recirculation bypass stalls.
* `flow_rate_lpm` drops concurrently from nominal ($46\text{--}53\ \text{L/min}$) down to $18.2\text{--}20.2\ \text{L/min}$.

#### 4.6 Differential Diagnosis
* Distinguish from **`clogged_filter`**: `overheating_pump` occurs on `Pump-*` units, exhibits extreme casing `temperature_c` ($> 95^\circ\text{C}$), and triggers `ALM-201` / `ALM-205`. `clogged_filter` occurs on `FilterUnit-*` assets with elevated `differential_pressure_bar` ($\sim 2.55\ \text{bar}$) and no thermal excursion.
* Distinguish from **`coolant_leak`**: `coolant_leak` occurs on `Chiller-*` units where `coolant_level_pct` drops below $40\%$ and discharge temperature stays below $40^\circ\text{C}$.

#### 4.7 Diagnostic Probe Verification
* **Probe:** `thermal_and_flow_check`
* **Expected Fault Result:** `"Coolant return delta-T critical; partial impeller obstruction"`

#### 4.8 Step-by-Step Corrective Procedure
1. Shut down the pump drive, isolate suction and discharge block valves, and allow casing temperature to cool below $50^\circ\text{C}$.
2. Flush and inspect the auxiliary seal-cooling loop for scale buildup, air pockets, or pinched return lines.
3. Open the pump volute inspection cover, remove fibrous or particulate debris lodged in the impeller eye and vanes, and verify free manual rotation.
4. Re-prime the casing, restore coolant jacket flow, and restart while verifying flow recovery above $45\ \text{L/min}$.
5. **Canonical Corrective Action Token:** `inspect_coolant_loop_and_clear_impeller_blockage`

---

### SOP-03: Pump Suction Cavitation (`pump_cavitation`)
* **Subsystem Category:** Hydraulic (`Pump-*`)
* **Alarm Signature:**
  * **Primary (`CRITICAL`):** `ALM-210: LOW_SUCTION_PRESSURE`
  * **Secondary (`WARNING`):** `ALM-101: HIGH_VIBRATION`

#### 4.9 Physical Mechanism & Telemetry Signature
When Net Positive Suction Head Available ($\text{NPSH}_A$) falls below Net Positive Suction Head Required ($\text{NPSH}_R$) due to inlet throttling, vapor pockets form at the impeller eye and collapse violently in high-pressure discharge zones. Over 35 minutes:
* `suction_pressure_bar` declines steadily from $1.90\text{--}2.29\ \text{bar}$ down to $0.45\text{--}0.55\ \text{bar}$.
* `vibration_mm_s` escalates concurrently from $0.87\text{--}1.22\ \text{mm/s}$ up to $8.20\ \text{mm/s}$ due to broadband implosion shockwaves.

#### 4.10 Differential Diagnosis
* Notice that `ALM-101: HIGH_VIBRATION` appears here as a **secondary `WARNING`** rather than the primary `CRITICAL` alarm, and the asset is `Pump-*` with falling `suction_pressure_bar` rather than rising `temperature_c`.

#### 4.11 Diagnostic Probe Verification
* **Probe:** `acoustic_cavitation_scan`
* **Expected Fault Result:** `"Broadband vapor bubble implosion spikes on inlet side"`

#### 4.12 Step-by-Step Corrective Procedure
1. Verify that the upstream suction supply tank level is within nominal head limits and that the suction isolation valve is $100\%$ open.
2. Open the high-point casing and suction-header air bleed valves until a steady, bubble-free liquid stream emerges.
3. Increase upstream suction head pressure (via supply header regulator or booster feed) until `suction_pressure_bar` stabilizes above $1.8\ \text{bar}$ and vibration drops below $1.5\ \text{mm/s}$.
4. **Canonical Corrective Action Token:** `increase_suction_head_and_bleed_trapped_air`

---

### SOP-04: RTD / Transmitter Calibration Drift (`sensor_drift`)
* **Subsystem Category:** Instrumentation (`TempSensor-*`)
* **Alarm Signature:**
  * **Primary (`CRITICAL`):** `ALM-302: SIGNAL_OFFSET_DEVIATION`
  * **Secondary (`WARNING`):** *None*

#### 4.13 Physical Mechanism & Telemetry Signature
Aging of the platinum RTD sensing element, bridge resistor fatigue, or analog-to-digital reference drift introduces a progressive positive zero-point bias even while true environmental temperature remains stable or declines slightly. Over 35 minutes:
* `temperature_c` ramps upward linearly from $19.5\text{--}22.8^\circ\text{C}$ to $42.0\text{--}45.5^\circ\text{C}$.
* `ambient_ref_c` remains stable between $20.8^\circ\text{C}$ and $25.9^\circ\text{C}$, creating an unphysical divergence exceeding $+18^\circ\text{C}$.

#### 4.14 Differential Diagnosis
* Unlike `overheating_pump` or `bearing_wear`, no mechanical vibration, flow drop, or secondary warning alarm occurs. Comparing `temperature_c` against `ambient_ref_c` confirms a pure instrumentation offset rather than a real thermal event.

#### 4.15 Diagnostic Probe Verification
* **Probe:** `calibration_loop_check`
* **Expected Fault Result:** `"Zero-point offset +18.4 C against reference RTD probe"`

#### 4.16 Step-by-Step Corrective Procedure
1. Connect a certified dry-block calibrator or reference RTD simulator to the `TempSensor-*` transmitter loop.
2. Perform a two-point zero and span trim adjustment to eliminate the $+18.4^\circ\text{C}$ offset bias.
3. Re-install the probe in its thermowell and confirm that reported `temperature_c` tracks `ambient_ref_c` within $\pm 0.5^\circ\text{C}$.
4. **Canonical Corrective Action Token:** `recalibrate_sensor_and_verify_reference_probe`

---

### SOP-05: Loose Field Bus Wiring Terminal (`loose_wiring_terminal`)
* **Subsystem Category:** Electrical (`SensorNode-*`)
* **Alarm Signature:**
  * **Primary (`CRITICAL`):** `ALM-310: INTERMITTENT_OPEN_CIRCUIT`
  * **Secondary (`WARNING`):** `ALM-314: CRC_FRAMING_ERRORS`

#### 4.17 Physical Mechanism & Telemetry Signature
Thermal cycling or machine vibration loosens screw-clamp terminals on RS-485 differential pairs (`A`/`B`) or degrades cable shield drain grounding, inducing common-mode electrical noise and corrupted serial frames. Over 35 minutes:
* `signal_noise_mv` rises steadily from $1.8\text{--}5.5\ \text{mV}$ to $50.2\text{--}70.5\ \text{mV}$.
* `packet_loss_pct` climbs moderately from $0.5\text{--}0.8\%$ to $10.0\text{--}10.5\%$, accompanied by `ALM-314: CRC_FRAMING_ERRORS`.

#### 4.18 Differential Diagnosis
* Distinguish from **`network_congestion`**: `loose_wiring_terminal` occurs on `SensorNode-*` assets, exhibits rising `signal_noise_mv` ($50\text{--}70\ \text{mV}$), caps packet loss near $\sim 10\%$, and generates `ALM-314: CRC_FRAMING_ERRORS`. `network_congestion` occurs on `Gateway-*` assets with severe packet loss ($25.5\%\text{--}27.5\%$), high latency ($475\text{--}485\ \text{ms}$), and `ALM-403: BROKER_QUEUE_BACKLOG`.

#### 4.19 Diagnostic Probe Verification
* **Probe:** `continuity_and_ripple_test`
* **Expected Fault Result:** `"Intermittent impedance spikes on RS-485 terminal B"`

#### 4.20 Step-by-Step Corrective Procedure
1. Inspect the RS-485 terminal block at the affected `SensorNode-*` enclosure for oxidized strands, backed-out clamp screws, or loose ferrules.
2. Re-strip and crimp insulated bootlace ferrules if necessary, then torque all terminal block screws to $0.5\ \text{N}\cdot\text{m}$.
3. Verify single-point continuity of the twisted-pair foil shield drain to the instrumentation ground busbar.
4. Confirm that `signal_noise_mv` drops below $6\ \text{mV}$ and CRC framing errors cease.
5. **Canonical Corrective Action Token:** `torque_terminal_block_screws_and_secure_shield_ground`

---

### SOP-06: Edge Gateway Network Congestion (`network_congestion`)
* **Subsystem Category:** Communication (`Gateway-*`)
* **Alarm Signature:**
  * **Primary (`CRITICAL`):** `ALM-401: TELEMETRY_PACKET_DROP`
  * **Secondary (`WARNING`):** `ALM-403: BROKER_QUEUE_BACKLOG`

#### 4.21 Physical Mechanism & Telemetry Signature
Unsynchronized high-frequency polling bursts or unprioritized bulk telemetry uploads saturate the edge gateway's transmit (TX) ring buffer and upstream MQTT broker queue. Over 35 minutes:
* `packet_loss_pct` escalates rapidly from $< 0.35\%$ to $25.5\%\text{--}27.5\%$.
* `latency_ms` increases linearly from $2.9\text{--}29.4\ \text{ms}$ up to $475.0\text{--}485.0\ \text{ms}$.

#### 4.22 Differential Diagnosis
* Occurs exclusively on `Gateway-*` devices and pairs high round-trip `latency_ms` ($> 450\ \text{ms}$) with `ALM-403: BROKER_QUEUE_BACKLOG`.

#### 4.23 Diagnostic Probe Verification
* **Probe:** `network_ping_and_buffer`
* **Expected Fault Result:** `"TX ring buffer 96% full; burst traffic exceeding bandwidth"`

#### 4.24 Step-by-Step Corrective Procedure
1. Access the `Gateway-*` network management interface and inspect active southbound polling intervals.
2. Throttle non-critical bulk telemetry polling rates (e.g., shift from $100\ \text{ms}$ burst polling to $1000\ \text{ms}$ staggered schedules).
3. Enable IEEE 802.1p / DSCP Quality-of-Service (QoS) traffic prioritization so critical `ALM-*` frames preempt diagnostic batch uploads.
4. Verify TX ring buffer utilization drops below $35\%$ and round-trip latency returns below $30\ \text{ms}$.
5. **Canonical Corrective Action Token:** `throttle_polling_rate_and_enable_qos_priority`

---

### SOP-07: Misconfigured PLC Alarm Setpoint (`misconfigured_threshold`)
* **Subsystem Category:** Configuration (`PLC-*`)
* **Alarm Signature:**
  * **Primary (`CRITICAL`):** `ALM-501: FALSE_HIGH_PRESSURE_TRIP`
  * **Secondary (`WARNING`):** `ALM-509: CONFIG_CHECKSUM_CHANGED`

#### 4.25 Physical Mechanism & Telemetry Signature
An unauthorized or erroneous parameter write lowers a PLC high-pressure trip register below the normal operating band of the process line, causing continuous nuisance trips despite healthy physical line pressure. Over 35 minutes:
* `pressure_bar` remains flat and completely within normal process limits ($5.80\text{--}6.35\ \text{bar}$, well below the true $7.5\ \text{bar}$ design ceiling).
* `cpu_load_pct` drifts upward slightly from $\sim 19\%\text{--}28\%$ to $26.5\%\text{--}32.5\%$ due to continuous alarm-handling interrupt overhead.

#### 4.26 Differential Diagnosis
* Distinguish from **`plc_memory_leak`**: Both occur on `PLC-*` units, but `misconfigured_threshold` monitors `pressure_bar` + `cpu_load_pct` with `ALM-501` / `ALM-509`, whereas `plc_memory_leak` monitors `memory_usage_pct` ($> 92\%$) + `scan_cycle_ms` ($110\ \text{ms}$) with `ALM-512` / `ALM-515`.

#### 4.27 Diagnostic Probe Verification
* **Probe:** `config_audit`
* **Expected Fault Result:** `"High-alarm setpoint altered from 7.5 bar to 5.5 bar"`

#### 4.28 Step-by-Step Corrective Procedure
1. Compare the active PLC holding register map against the golden baseline configuration file in the engineering workstation repository.
2. Write the nominal high-pressure alarm threshold (`7.5 bar`) back into the PLC configuration register and lock write-access permissions.
3. Verify that `ALM-501` clears immediately and the configuration checksum matches the approved baseline.
4. **Canonical Corrective Action Token:** `restore_nominal_alarm_threshold_in_plc_register`

---

### SOP-08: PLC Runtime Socket / Heap Memory Leak (`plc_memory_leak`)
* **Subsystem Category:** Software (`PLC-*`)
* **Alarm Signature:**
  * **Primary (`CRITICAL`):** `ALM-512: PLC_RAM_CRITICAL`
  * **Secondary (`WARNING`):** `ALM-515: SCAN_CYCLE_OVERRUN`

#### 4.29 Physical Mechanism & Telemetry Signature
Unclosed Modbus TCP client socket descriptors accumulate in the PLC runtime heap, exhausting free RAM and starving deterministic ladder/structured-text scan execution. Over 35 minutes:
* `memory_usage_pct` climbs linearly from $30\%\text{--}43\%$ to critical saturation at $92.1\%\text{--}92.5\%$.
* `scan_cycle_ms` degrades severely from nominal ($4.3\text{--}9.1\ \text{ms}$) to $110.0\text{--}110.5\ \text{ms}$, triggering `ALM-515: SCAN_CYCLE_OVERRUN`.

#### 4.30 Differential Diagnosis
* Rapidly rising `memory_usage_pct` ($> 90\%$) paired with `scan_cycle_ms` exceeding $100\ \text{ms}$ uniquely identifies runtime heap exhaustion rather than a configuration threshold mismatch.

#### 4.31 Diagnostic Probe Verification
* **Probe:** `runtime_heap_dump`
* **Expected Fault Result:** `"4,120 unfreed Modbus TCP session handles in heap"`

#### 4.32 Step-by-Step Corrective Procedure
1. Place downstream controlled actuators into safe hold state prior to runtime maintenance.
2. Flush all orphaned/unclosed Modbus TCP socket buffers and enforce idle socket keep-alive timeouts.
3. Perform a warm restart of the PLC soft-runtime engine and confirm heap usage drops below $40\%$ with scan cycle times under $10\ \text{ms}$.
4. **Canonical Corrective Action Token:** `flush_unclosed_socket_buffers_and_restart_runtime`

---

### SOP-09: Hydraulic Filter Cartridge Fouling (`clogged_filter`)
* **Subsystem Category:** Hydraulic (`FilterUnit-*`)
* **Alarm Signature:**
  * **Primary (`CRITICAL`):** `ALM-601: HIGH_DIFFERENTIAL_PRESSURE`
  * **Secondary (`WARNING`):** *None*

#### 4.33 Physical Mechanism & Telemetry Signature
Particulate loading across the primary filter mesh increases flow resistance, building upstream backpressure while starving downstream volumetric flow. Over 35 minutes:
* `differential_pressure_bar` rises steadily from $0.13\text{--}0.31\ \text{bar}$ up to $2.55\ \text{bar}$.
* `flow_rate_lpm` drops concurrently from $47.9\text{--}52.9\ \text{L/min}$ down to $20.5\text{--}22.1\ \text{L/min}$.

#### 4.34 Differential Diagnosis
* Occurs on `FilterUnit-*` assets with monotonic `differential_pressure_bar` growth and gradual `flow_rate_lpm` decay, and triggers only `ALM-601: HIGH_DIFFERENTIAL_PRESSURE` without thermal or actuator current anomalies.

#### 4.35 Diagnostic Probe Verification
* **Probe:** `dp_transducer_check`
* **Expected Fault Result:** `"Inlet 6.3 bar vs outlet 3.7 bar across primary mesh"`

#### 4.36 Step-by-Step Corrective Procedure
1. Open the parallel bypass loop valve to maintain uninterrupted downstream process flow.
2. Close the primary filter housing inlet and outlet isolation valves and depressurize the canister via the drain vent.
3. Remove the fouled filter element, inspect the housing sump, install a new rated filter cartridge with fresh Viton O-rings, and return flow through the primary housing.
4. Confirm `differential_pressure_bar` returns below $0.35\ \text{bar}$ and flow exceeds $48\ \text{L/min}$.
5. **Canonical Corrective Action Token:** `isolate_bypass_and_replace_filter_cartridge`

---

### SOP-10: Control Valve Stuck Closed (`valve_stuck_closed`)
* **Subsystem Category:** Actuator (`Valve-*`)
* **Alarm Signature:**
  * **Primary (`CRITICAL`):** `ALM-701: VALVE_POSITION_MISMATCH`
  * **Secondary (`WARNING`):** `ALM-704: ZERO_DOWNSTREAM_FLOW`

#### 4.37 Physical Mechanism & Telemetry Signature
Mechanical binding, stem galling, or debris wedged in the valve seat prevents the plug from opening when commanded, causing the electric/electro-pneumatic actuator to drive to maximum stall current ($19.5\text{--}20.3\ \text{mA}$) while downstream flow collapses. Over 35 minutes:
* Either `flow_rate_lpm` drops abruptly mid-window from $\sim 47\text{--}54\ \text{L/min}$ to $0.0\text{--}1.8\ \text{L/min}$ as `actuator_current_ma` jumps from $\sim 8\text{--}12\ \text{mA}$ to $\sim 19.5\text{--}20.3\ \text{mA}$, or `flow_rate_lpm` ramps down linearly to $1.2\ \text{L/min}$ as `actuator_current_ma` climbs from $11.2\ \text{mA}$ to $20.0\ \text{mA}$.

#### 4.38 Differential Diagnosis
* High `actuator_current_ma` ($\approx 20\ \text{mA}$ full-scale drive) paired with near-zero `flow_rate_lpm` ($0\text{--}1.2\ \text{L/min}$) on a `Valve-*` asset distinguishes a seized actuator stem from upstream pump or filter restrictions.

#### 4.39 Diagnostic Probe Verification
* **Probe:** `valve_stroke_test`
* **Expected Fault Result:** `"Commanded 80% open; feedback stem position stuck at 4%"`

#### 4.40 Step-by-Step Corrective Procedure
1. Switch the valve positioner to local manual mode and isolate process line pressure if packing adjustment is required.
2. Inspect and clean the actuator stem, loosen over-tightened gland packing nuts, and apply high-temperature PTFE stem lubricant to free the seized travel assembly.
3. Run an automated full-stroke ($0\%\text{--}100\%$) positioner auto-calibration routine and verify stem feedback tracks command signal within $\pm 1\%$.
4. **Canonical Corrective Action Token:** `free_actuator_stem_and_recalibrate_positioner`

---

### SOP-11: 24V DC Bus Power Supply Sag (`power_supply_sag`)
* **Subsystem Category:** Electrical (`PowerNode-*`)
* **Alarm Signature:**
  * **Primary (`CRITICAL`):** `ALM-801: DC_BUS_UNDERVOLTAGE`
  * **Secondary (`WARNING`):** `ALM-803: BROWNOUT_RESET_WARN`

#### 4.41 Physical Mechanism & Telemetry Signature
Degraded bulk electrolytic output capacitors in the switch-mode 24V DC power supply increase equivalent series resistance (ESR), causing rail voltage to droop steadily as downstream current demand rises. Over 35 minutes:
* `bus_voltage_v` sags monotonically from nominal ($23.86\text{--}24.40\ \text{V}$) down to brownout levels ($18.90\text{--}19.20\ \text{V}$).
* `current_draw_a` increases concurrently from $3.15\text{--}4.44\ \text{A}$ up to $6.70\ \text{A}$.

#### 4.42 Differential Diagnosis
* Occurs on `PowerNode-*` units and pairs falling `bus_voltage_v` ($< 20\ \text{V}$) with rising `current_draw_a` ($> 6.5\ \text{A}$).

#### 4.43 Diagnostic Probe Verification
* **Probe:** `power_quality_trace`
* **Expected Fault Result:** `"24V rail dipping to 18.4V under load switching"`

#### 4.44 Step-by-Step Corrective Procedure
1. Transfer critical control loads to the redundant `N+1` 24V DC bus tie if available, or schedule a controlled node outage.
2. Isolate the degraded `PowerNode-*` supply module, discharge bulk bus capacitance, and replace the aged output capacitor bank / rectifier stage.
3. Re-energize the DC bus and verify steady regulation at $24.0\ \text{V} \pm 0.2\ \text{V}$ under dynamic load switching.
4. **Canonical Corrective Action Token:** `stabilize_dc_bus_and_replace_degraded_capacitor_bank`

---

### SOP-12: Chiller Closed-Loop Coolant Leak (`coolant_leak`)
* **Subsystem Category:** Thermal (`Chiller-*`)
* **Alarm Signature:**
  * **Primary (`CRITICAL`):** `ALM-901: LOW_COOLANT_LEVEL`
  * **Secondary (`WARNING`):** `ALM-904: CHILLER_DISCHARGE_HIGH`

#### 4.45 Physical Mechanism & Telemetry Signature
A weeping compression fitting, cracked manifold gasket, or loose hose clamp allows glycol-water coolant to escape the closed-loop chiller circuit, reducing reservoir inventory and degrading heat-exchanger thermal capacity. Over 35 minutes:
* `coolant_level_pct` drops linearly at $\sim 1.8\%/\text{min}$ from $83.4\%\text{--}94.9\%$ down to $30.5\%\text{--}37.5\%$.
* `temperature_c` (chiller discharge) climbs steadily from $16.3\text{--}20.5^\circ\text{C}$ up to $36.5\text{--}38.2^\circ\text{C}$.

#### 4.46 Differential Diagnosis
* Occurs exclusively on `Chiller-*` assets and is directly confirmed by declining `coolant_level_pct` ($< 40\%$) paired with rising discharge temperature.

#### 4.47 Diagnostic Probe Verification
* **Probe:** `loop_pressure_decay`
* **Expected Fault Result:** `"Reservoir dropping 1.8%/min; pressure decay confirmed"`

#### 4.48 Step-by-Step Corrective Procedure
1. Inspect supply and return manifold fittings, sight-glass seals, and heat-exchanger header joints on the `Chiller-*` skid to locate active weeping.
2. Tighten or re-seal the leaking manifold compression fitting with PTFE thread sealant / replacement EPDM gasket.
3. Top up the chiller reservoir with pre-mixed inhibited glycol coolant to $90\%$ nominal level, bleed trapped air, and verify loop pressure holds steady.
4. **Canonical Corrective Action Token:** `seal_manifold_fitting_and_refill_coolant_reservoir`

---

## 5. Quick-Reference Diagnostic Decision Rules for Agents & Operators

1. **Always check the `diagnostic_probe` result before committing a corrective action:** Every fault class has a deterministic physical or software probe signature that resolves ambiguity between correlated symptoms (for example, distinguishing `bearing_wear` from `pump_cavitation`, or `loose_wiring_terminal` from `network_congestion`).
2. **Match both the asset family and the primary alarm code:**
   * `Motor-*` + `ALM-101` $\rightarrow$ `bearing_wear`
   * `Pump-*` + `ALM-201` $\rightarrow$ `overheating_pump`
   * `Pump-*` + `ALM-210` $\rightarrow$ `pump_cavitation`
   * `TempSensor-*` + `ALM-302` $\rightarrow$ `sensor_drift`
   * `SensorNode-*` + `ALM-310` $\rightarrow$ `loose_wiring_terminal`
   * `Gateway-*` + `ALM-401` $\rightarrow$ `network_congestion`
   * `PLC-*` + `ALM-501` $\rightarrow$ `misconfigured_threshold`
   * `PLC-*` + `ALM-512` $\rightarrow$ `plc_memory_leak`
   * `FilterUnit-*` + `ALM-601` $\rightarrow$ `clogged_filter`
   * `Valve-*` + `ALM-701` $\rightarrow$ `valve_stuck_closed`
   * `PowerNode-*` + `ALM-801` $\rightarrow$ `power_supply_sag`
   * `Chiller-*` + `ALM-901` $\rightarrow$ `coolant_leak`
3. **Never alter frozen dataset files after indexing:** Store this manual alongside the frozen episode JSON files as an immutable reference corpus for all baseline and memory-augmented experimental runs.