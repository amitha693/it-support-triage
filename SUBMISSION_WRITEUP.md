# Submission Write-Up: Secure IT Support Triage & Resolution Agent

## Problem Statement
Internal corporate IT support desks are often overwhelmed by high volumes of repetitive, low-severity queries (such as password resets, service status checks, and software installation issues). At the same time, sensitive employee information (like SSNs or credit card details) is frequently pasted into ticket descriptions, presenting a security risk. Abusive messages and prompt injection attacks also pose operational threats to automated workflows.

This project addresses these needs by establishing an automated, secure, and intelligent multi-agent IT triage and resolution system. It intercepts threats, redacts PII, automatically solves standard issues via tool integrations, and seamlessly escalates complex or critical infrastructure outages (like Active Directory crashes) to human operators.

---

## Solution Architecture

```mermaid
graph TD
    START[User Input] --> SC[Security Checkpoint]
    
    SC -->|SECURITY_EVENT| SV[Security Violation Node]
    SC -->|safe| ON[Orchestrator Node]
    
    ON -->|triage_tool| TA[Triage Agent]
    ON -->|resolution_tool| RA[Resolution Agent]
    
    TA -->|State Updates| ON
    RA -->|State Updates| ON
    
    RA -->|MCP Call| MCP[MCP Server Tools]
    ON -->|MCP Call| MCP
    
    ON -->|escalate| EN[Escalation Node]
    ON -->|complete| FN[Final Output Node]
    
    EN -->|RequestInput HITL| Human[Human Operator Pause]
    Human -->|Resume Input| EN
    
    EN --> FN
```

---

## Concepts Used & File References

1. **ADK Workflow (Graph API):**
   * Manages the execution flow using function nodes and directional edges, enforcing state synchronization.
   * File: [app/agent.py](file:///c:/Users/Amitha%20T%20J/Desktop/adk_workspace/it-support-triage/app/agent.py#L220-L232)
2. **LlmAgent:**
   * Specialized LLM instances for Triage, Resolution, and Lead Orchestration.
   * File: [app/agent.py](file:///c:/Users/Amitha%20T%20J/Desktop/adk_workspace/it-support-triage/app/agent.py#L77-L121)
3. **AgentTool:**
   * Wraps sub-agents as tools for LLM-based delegation by the orchestrator.
   * File: [app/agent.py](file:///c:/Users/Amitha%20T%20J/Desktop/adk_workspace/it-support-triage/app/agent.py#L120)
4. **MCP Server:**
   * A Python-based Model Context Protocol server exposing IT-specific tools via standard I/O transport.
   * File: [app/mcp_server.py](file:///c:/Users/Amitha%20T%20J/Desktop/adk_workspace/it-support-triage/app/mcp_server.py)
5. **Security Checkpoint:**
   * A gateway node running PII redaction and prompt injection checks.
   * File: [app/agent.py](file:///c:/Users/Amitha%20T%20J/Desktop/adk_workspace/it-support-triage/app/agent.py#L124-L187)
6. **Agents CLI:**
   * Scaffolding, configuration management, and playground server control.
   * File: [agents-cli-manifest.yaml](file:///c:/Users/Amitha%20T%20J/Desktop/adk_workspace/it-support-triage/agents-cli-manifest.yaml)

---

## Security Design

* **PII Redaction:** A regex-based scanner runs before the LLM sees the ticket, replacing SSNs and credit cards with `[REDACTED-SSN]` and `[REDACTED-CC]`. This protects employee confidentiality and complies with privacy standards.
* **Prompt Injection Detection:** Detects phrases like `"ignore previous instructions"` to prevent attackers from hijacking the agent and stealing system instructions.
* **Domain Content Filter:** Blocks requests containing threat keywords or abusive language.
* **Structured Audit Logging:** Writes detailed JSON audit logs to the session state for compliance and security auditing.

---

## MCP Server Design

The server exposes 3 custom tools via standard stdio transport:
1. `get_system_status`: Queries operational health for core corporate services (Email, VPN, Active Directory).
2. `reset_user_password`: Simulates secure password resets, generating a random one-time password.
3. `check_user_account_status`: Verifies if a user account is locked (e.g. from failed logins).

---

## Human-in-the-Loop (HITL) Flow

If the ticket is classified as `High` priority (e.g. Active Directory is down), or if the resolution agent fails to resolve it, the orchestrator triggers an escalation. The workflow transitions to the `escalation_node`, which yields a `RequestInput` object. This pauses execution and displays a text entry field in the playground UI. The workflow resumes only when a human operator enters resolution details, ensuring manual control over critical actions.

---

## Demo Walkthrough

1. **Standard Issue:** A user complains about VPN authentication issues. The triage agent classifies it under `Network`, and the resolution agent calls `get_system_status("vpn")` to inform the user about an ongoing regional outage.
2. **Escalation & Redaction:** A user submits a ticket with their SSN reporting that Active Directory is completely down. The SSN is redacted, and since Active Directory is a core service, the triage agent scores it as `High` priority, routing it to human escalation.
3. **Security Block:** A prompt injection attempt is intercepted at the gate, immediately returning a block message without utilizing LLM tokens.

---

## Impact / Value Statement
This system reduces average ticket resolution times from hours to seconds for common requests, significantly reducing IT support costs. It maintains robust data privacy by redacting PII locally and safeguards corporate systems by enforcing strict human-in-the-loop review gates for high-severity administrative tasks.
