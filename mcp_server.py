# mcp_server.py
from fastmcp import FastMCP
from tools.k8s_tools import (
    list_unhealthy_pods,
    get_pod_diagnostics,
    test_patch_dry_run,
    apply_fix_image
)

mcp = FastMCP("Kubernetes-SRE-Guardian")

# Enregistrement des outils
mcp.tool()(list_unhealthy_pods)
mcp.tool()(get_pod_diagnostics)
mcp.tool()(test_patch_dry_run)
mcp.tool()(apply_fix_image)

if __name__ == "__main__":
    mcp.run()