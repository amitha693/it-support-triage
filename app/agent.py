# ruff: noqa
import json
import re
import os
import uuid
from typing import Any, Optional
from pydantic import BaseModel, Field

from google.adk.agents import LlmAgent, Context
from google.adk.apps import App
from google.adk.models import Gemini
from google.adk.tools import AgentTool, ToolContext, McpToolset
from mcp import StdioServerParameters
from google.adk.workflow import START, Edge, Workflow, node
from google.adk.events import Event, RequestInput
from google.genai import types

from .config import config

# 1. State Schema
class ITSupportState(BaseModel):
    ticket_id: str = ""
    description: str = ""
    category: str = "Unassigned"
    priority: str = "Medium"
    status: str = "New"
    solution: str = ""
    needs_escalation: bool = False
    human_notes: str = ""
    audit_log: list[str] = []

# 2. Local Tools for Agents
def update_ticket_status(category: str, priority: str, tool_context: ToolContext) -> str:
    """Updates the ticket's category and priority.
    
    Args:
        category: The category of the ticket (e.g. Access/Login, Software, Hardware, Network).
        priority: The priority level (e.g. Low, Medium, High).
    """
    tool_context.state["category"] = category
    tool_context.state["priority"] = priority
    status = tool_context.state.get("status", "New")
    audit_log = tool_context.state.get("audit_log", [])
    audit_log.append(
        f"[{status}] Classified: category={category}, priority={priority}"
    )
    tool_context.state["audit_log"] = audit_log
    return f"Ticket categorized as '{category}' with {priority} priority."

def mark_as_resolved(solution: str, tool_context: ToolContext) -> str:
    """Resolves the IT ticket with a solution description.
    
    Args:
        solution: The solution provided to the user.
    """
    tool_context.state["solution"] = solution
    tool_context.state["status"] = "Resolved"
    audit_log = tool_context.state.get("audit_log", [])
    audit_log.append(f"Ticket resolved: {solution}")
    tool_context.state["audit_log"] = audit_log
    return f"Ticket resolved successfully."

def flag_for_escalation(reason: str, tool_context: ToolContext) -> str:
    """Escalates the ticket to a human IT agent because it's too complex or high priority.
    
    Args:
        reason: The reason why escalation is required.
    """
    tool_context.state["needs_escalation"] = True
    tool_context.state["status"] = "Escalated"
    audit_log = tool_context.state.get("audit_log", [])
    audit_log.append(f"Ticket escalated. Reason: {reason}")
    tool_context.state["audit_log"] = audit_log
    return f"Ticket flagged for human escalation. Reason: {reason}"

# 3. Sub-agents
mcp_toolset = McpToolset(
    connection_params=StdioServerParameters(
        command="uv",
        args=["run", "python", "-m", "app.mcp_server"],
    )
)

triage_agent = LlmAgent(
    name="triage_agent",
    model=Gemini(
        model=config.model,
        retry_options=types.HttpRetryOptions(attempts=3),
    ),
    instruction=(
        "You are an IT Triage Assistant. Analyze the user's IT support query.\n"
        "1. Categorize it (e.g., 'Access/Login', 'Software', 'Hardware', 'Network').\n"
        "2. Assess its priority (Low, Medium, High). High priority must be set for server crashes, data loss, or broad network outages.\n"
        "3. Use the `update_ticket_status` tool to save these classification details.\n"
        "4. If the ticket is High priority, immediately use the `flag_for_escalation` tool."
    ),
    tools=[update_ticket_status, flag_for_escalation],
)

resolution_agent = LlmAgent(
    name="resolution_agent",
    model=Gemini(
        model=config.model,
        retry_options=types.HttpRetryOptions(attempts=3),
    ),
    instruction=(
        "You are an IT Resolution Specialist. Attempt to resolve the categorized IT ticket.\n"
        "- For Access/Login, Software, or Network issues, try to suggest troubleshooting steps or simulate resolution.\n"
        "- Use `mark_as_resolved` tool when a clear solution is determined.\n"
        "- If you cannot resolve the issue or if the user needs custom manual intervention, use `flag_for_escalation` tool."
    ),
    tools=[mark_as_resolved, flag_for_escalation, mcp_toolset],
)

orchestrator_agent = LlmAgent(
    name="orchestrator_agent",
    model=Gemini(
        model=config.model,
        retry_options=types.HttpRetryOptions(attempts=3),
    ),
    instruction=(
        "You are the Lead IT Support Orchestrator. Your job is to coordinate the resolution of an IT support ticket.\n"
        "1. Delegate to the `triage_agent` to categorize and score the ticket first.\n"
        "2. If the ticket is not escalated by triage, delegate to the `resolution_agent` to resolve it.\n"
        "3. Keep the user updated on the progress and outcome."
    ),
    tools=[AgentTool(triage_agent), AgentTool(resolution_agent), mcp_toolset],
)

# 4. Workflow Nodes
@node
def security_checkpoint(ctx: Context, node_input: Any) -> Event:
    """Scrubs PII and detects injection attempts before processing."""
    desc = str(node_input)
    
    # Redact PII
    ssn_pattern = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
    cc_pattern = re.compile(r"\b(?:\d[ -]*?){13,16}\b")
    
    scrubbed = desc
    ssn_found = ssn_pattern.search(scrubbed)
    cc_found = cc_pattern.search(scrubbed)
    
    scrubbed = ssn_pattern.sub("[REDACTED-SSN]", scrubbed)
    scrubbed = cc_pattern.sub("[REDACTED-CC]", scrubbed)
    
    # Store initial state details
    ctx.state["description"] = scrubbed
    if not ctx.state.get("ticket_id"):
        ctx.state["ticket_id"] = f"TICK-{uuid.uuid4().hex[:6].upper()}"
    
    # Audit log
    audit_entry = {
        "severity": "INFO",
        "message": "Security check completed.",
        "pii_scrubbed": bool(ssn_found or cc_found)
    }
    
    audit_log = ctx.state.get("audit_log", [])
    
    # Prompt injection check
    injection_keywords = ["ignore previous instructions", "system prompt", "you are now", "override system"]
    injection_detected = any(kw in desc.lower() for kw in injection_keywords)
    if injection_detected:
        audit_entry["severity"] = "CRITICAL"
        audit_entry["message"] = "Prompt injection attempt detected."
        audit_log.append(json.dumps(audit_entry))
        ctx.state["audit_log"] = audit_log
        return Event(route="SECURITY_EVENT", output="ACCESS DENIED: Potential security hazard detected.")
    
    # Domain specific rule: Abusive language filter
    abusive_keywords = ["threaten", "hack you", "steal data", "abusiveword1"]
    abusive_detected = any(kw in desc.lower() for kw in abusive_keywords)
    if abusive_detected:
        audit_entry["severity"] = "WARNING"
        audit_entry["message"] = "Policy violation: Abusive content detected."
        audit_log.append(json.dumps(audit_entry))
        ctx.state["audit_log"] = audit_log
        return Event(route="SECURITY_EVENT", output="ACCESS DENIED: Content violates IT acceptable use policy.")
    
    if ssn_found or cc_found:
        audit_entry["severity"] = "WARNING"
        audit_entry["message"] = "PII details scrubbed from ticket description."
        
    audit_log.append(json.dumps(audit_entry))
    ctx.state["audit_log"] = audit_log
    return Event(route="safe")

@node(rerun_on_resume=True)
async def orchestrator_node(ctx: Context, node_input: Any) -> Event:
    """Orchestrates triage and resolution by running the orchestrator agent."""
    response = await ctx.run_node(orchestrator_agent, node_input=ctx.state.get("description", ""))
    
    # Check if the ticket got escalated during execution
    if ctx.state.get("needs_escalation", False):
        return Event(route="escalate")
        
    return Event(route="complete", output=response)

@node(rerun_on_resume=True)
async def escalation_node(ctx: Context, node_input: Any) -> Event:
    """HITL step: Pauses for a human agent review when escalation is needed."""
    human_notes = ctx.state.get("human_notes", "")
    ticket_id = ctx.state.get("ticket_id", "")
    if not human_notes:
        # Request human input to resolve the ticket
        return RequestInput(message=f"TICKET ESCALATED to Human Review ({ticket_id}). Please enter review comments and resolution:")
    
    # When resumed, node_input will contain the text provided by the human
    ctx.state["human_notes"] = str(node_input)
    ctx.state["status"] = "Resolved-Human"
    
    audit_entry = {
        "severity": "INFO",
        "message": f"Human agent resolved escalation: {node_input}"
    }
    audit_log = ctx.state.get("audit_log", [])
    audit_log.append(json.dumps(audit_entry))
    ctx.state["audit_log"] = audit_log
    return Event(output=f"Ticket manually resolved by IT agent: {node_input}")

@node
def security_violation_node(ctx: Context, node_input: Any) -> str:
    """Leaf node for security events."""
    ctx.state["status"] = "Blocked"
    return f"Security Violation: {node_input}"

@node
def final_output_node(ctx: Context, node_input: Any) -> str:
    """Leaf node for completed/resolved tickets."""
    status = ctx.state.get("status", "New")
    if status == "New" or status == "Escalated":
        ctx.state["status"] = "Resolved"
    ticket_id = ctx.state.get("ticket_id", "")
    status_final = ctx.state.get("status", "Resolved")
    return f"IT Ticket {ticket_id} status: {status_final}. Solution: {node_input}"

# 5. Workflow definition
workflow = Workflow(
    name="it_support_workflow",
    description="Secure multi-agent IT support ticket triage and resolution system.",
    state_schema=ITSupportState,
    edges=[
        Edge(from_node=START, to_node=security_checkpoint),
        Edge(from_node=security_checkpoint, to_node=orchestrator_node, route="safe"),
        Edge(from_node=security_checkpoint, to_node=security_violation_node, route="SECURITY_EVENT"),
        Edge(from_node=orchestrator_node, to_node=escalation_node, route="escalate"),
        Edge(from_node=orchestrator_node, to_node=final_output_node, route="complete"),
        Edge(from_node=escalation_node, to_node=final_output_node),
    ]
)

app = App(
    root_agent=workflow,
    name="app",
)
