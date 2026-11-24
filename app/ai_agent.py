from app.inventory_sync import get_live_stock
import os
from typing import Annotated, TypedDict
from dotenv import load_dotenv
from langchain_core.messages import SystemMessage
from langchain_core.tools import tool
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode
from app.models import Product, CustomerOrder

load_dotenv()

class AgentState(TypedDict):
    messages: Annotated[list, add_messages]

def build_wms_agent(user_role: str, client_id: int | None = None, model_name: str = "gemini-3.8-flash"):
    @tool
    def check_live_inventory(query: str = "") -> str:
        """Search oil products and check live warehouse stock quantities by SKU or product name."""
        q = query.strip()
        if q:
            items = Product.query.filter(
                (Product.name.ilike(f"%{q}%")) | (Product.sku.ilike(f"%{q}%"))
            ).all()
        else:
            items = Product.query.order_by(Product.id.asc()).all()
        if not items:
            return f"No products found matching '{query}'."
        lines = []
        for p in items:
            qty, _ = get_live_stock(p)
            unit = getattr(p, "unit", "Units")
            price = getattr(p, "unit_price", getattr(p, "selling_price", 0))
            lines.append(f"- [{p.sku}] {p.name}: {qty} {unit} available (Rate: Rs. {price})")
        return "\n".join(lines)

    @tool
    def get_low_stock_alerts() -> str:
        """List all warehouse oil products that are low or critical in stock."""
        items = Product.query.all()
        low = []
        for p in items:
            qty, _ = get_live_stock(p)
            reorder = int(getattr(p, "reorder_level", 15) or 15)
            if int(qty or 0) <= reorder:
                low.append(f"- {p.name} ({p.sku}): Only {qty} left (Reorder level: {reorder})")
        return "\n".join(low) if low else "All warehouse items are currently in healthy stock."

    @tool
    def check_orders() -> str:
        """Check recent orders. Admins see all recent orders; Clients only see their own orders."""
        q = CustomerOrder.query
        if user_role.lower() == "client" and client_id:
            q = q.filter_by(client_id=client_id)
        orders = q.order_by(CustomerOrder.id.desc()).limit(10).all()
        if not orders:
            return "No orders found."
        out = []
        for o in orders:
            num = getattr(o, "order_number", f"ORD-{o.id}")
            st = getattr(o, "status", "PENDING")
            tot = getattr(o, "total_amount", 0)
            out.append(f"- {num} | Status: {st} | Total: Rs. {tot}")
        return "\n".join(out)

    tools = [check_live_inventory, get_low_stock_alerts, check_orders]

    llm = ChatGoogleGenerativeAI(
        model=model_name,
        google_api_key=os.getenv("GEMINI_API_KEY"),
        temperature=0.2,
        max_retries=1
    ).bind_tools(tools)

    sys_prompt = (
        f"You are MOLOGIX AI Warehouse Copilot. Current user role: {user_role}. "
        "Reply concisely and helpfully in the user's language (Roman Urdu or English). "
        "Always use your database tools to check real stock and orders before answering. "
        "Never reveal other clients' private data."
    )

    def agent_node(state: AgentState):
        msgs = [SystemMessage(content=sys_prompt)] + state["messages"]
        return {"messages": [llm.invoke(msgs)]}

    def should_continue(state: AgentState):
        last = state["messages"][-1]
        return "tools" if getattr(last, "tool_calls", None) else END

    graph = StateGraph(AgentState)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", ToolNode(tools))
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", should_continue, ["tools", END])
    graph.add_edge("tools", "agent")
    return graph.compile()
