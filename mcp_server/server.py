import sys
import os

sys.path.append(os.path.join(os.path.dirname(__file__), "tools"))

from mcp.server.mcpserver import MCPServer
from rag_tools import search_knowledge_base
from email_tools import send_email

mcp = MCPServer("voice-assistant-tools")


@mcp.tool()
def rag_search(query: str) -> str:
    """Search the FAST-NUCES knowledge base for relevant information to answer a question."""
    result = search_knowledge_base(query)
    if result["status"] == "success" and result["results"]:
        return "\n\n".join(result["results"])
    return "No relevant information found in the knowledge base."


@mcp.tool()
def send_email_tool(to: str, subject: str, body: str) -> str:
    """Send an email on behalf of the user. Use this when the user explicitly asks to send/email something."""
    result = send_email(to, subject, body)
    if result["status"] == "success":
        return f"Email sent successfully to {to}."
    return f"Failed to send email: {result.get('error', 'unknown error')}"


if __name__ == "__main__":
    mcp.run()