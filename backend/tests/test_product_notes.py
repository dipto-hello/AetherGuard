"""Claim judge RAG: the right product notes reach the prompt, and nothing else does."""
from app.agent.core import SupportAgent
from app.agent.knowledge import retrieve


def test_retrieves_notes_for_named_products_in_both_languages():
    assert retrieve("The ORD-105 water bottle lid warped in the dishwasher")[0].startswith("Water bottle:")
    assert retrieve("অর্ডার ORD-103 এর ঘড়িটি বাক্স খুলেই দেখি কাচ ভাঙা")[0].startswith("Smartwatch:")
    assert {n.split(":")[0] for n in retrieve("My laptop and headphones both broke")} == {"Laptop", "Wireless headphones"}
    assert len(retrieve("laptop headphones watch bottle")) == 2


def test_unrelated_text_retrieves_nothing():
    assert retrieve("Something is wrong with ORD-103. I occupied the cupboard.") == []
    assert retrieve("") == []


def test_notes_sit_between_policy_and_ticket_in_the_prompt():
    agent = SupportAgent.__new__(SupportAgent)
    prompt = agent._claim_prompt("My laptop arrived cracked", False, "Call judge_claim exactly once.")
    assert prompt.index("</refund_policy>") < prompt.index("<product_notes>") < prompt.index("<ticket>")
    assert "Laptop:" in prompt and "follow the refund policy" in prompt
    assert "<product_notes>" not in agent._claim_prompt("Something is wrong", False, "")
