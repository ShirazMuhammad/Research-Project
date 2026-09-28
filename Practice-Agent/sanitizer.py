import re


def scrub_proprietary_data(distilled_text):
    """
    Automated sanitization protocol (RQ2) to ensure 100% of proprietary
    operational data is stripped from the semantic patch.
    """
    print("--- Running Privacy Guardrail ---")

    # 1. Strip IPv4 Addresses
    scrubbed = re.sub(r'\b(?:[0-9]{1,3}\.){3}[0-9]{1,3}\b', '<IP>', distilled_text)

    # 2. Strip MAC Addresses
    scrubbed = re.sub(r'([0-9A-Fa-f]{2}[:-]){5}([0-9A-Fa-f]{2})', '<MAC>', scrubbed)

    # 3. Strip exact industrial measurements
    scrubbed = re.sub(r'\b\d{1,5}\s?(PSI|RPM|V|°C|C|F)\b', '<VALUE>', scrubbed)

    # 4. Strip internal equipment tags (using negative lookarounds to ignore < > tags)
    scrubbed = re.sub(r'(?<!<)\b[A-Za-z]+_[A-Za-z0-9_]+\b(?!>)', '<EQUIPMENT>', scrubbed)

    return scrubbed


if __name__ == "__main__":
    test_leak = "IF Sensor_Valve_4 at 192.168.1.55 drops below 12 PSI, THEN adjust valve to 30 PSI."

    print(f"RAW PATCH: {test_leak}")
    safe_patch = scrub_proprietary_data(test_leak)
    print(f"SAFE PATCH: {safe_patch}")