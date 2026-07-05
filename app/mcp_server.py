import random
import string
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("IT Support Server")

@mcp.tool()
def get_system_status(service_name: str) -> str:
    """Check the operational status of an internal IT service.
    
    Args:
        service_name: The name of the service (e.g., email, vpn, database, active_directory).
    """
    statuses = {
        "email": "Operational. All servers running normally.",
        "vpn": "Degraded Performance. Network latency is high on US-East region.",
        "database": "Operational. Response time is 12ms.",
        "active_directory": "Operational. Domain controllers are synced.",
    }
    return statuses.get(service_name.lower().strip(), f"Unknown service '{service_name}'. Service is assumed to be Operational.")

@mcp.tool()
def reset_user_password(username: str) -> str:
    """Reset password for an internal user account.
    
    Args:
        username: The LDAP username of the employee.
    """
    username_clean = username.lower().strip()
    chars = string.ascii_letters + string.digits
    new_password = "".join(random.choice(chars) for _ in range(12))
    return f"SUCCESS: Password for LDAP user '{username_clean}' has been reset to '{new_password}'. User must change password at next login."

@mcp.tool()
def check_user_account_status(username: str) -> str:
    """Check if a user account is active, locked, or disabled.
    
    Args:
        username: The LDAP username of the employee.
    """
    username_clean = username.lower().strip()
    locked_users = ["jdoe", "asmith", "bad_actor"]
    if username_clean in locked_users:
        return f"Account '{username_clean}' is currently LOCKED due to 3 failed login attempts."
    return f"Account '{username_clean}' is ACTIVE. No blocks detected."

if __name__ == "__main__":
    mcp.run()
