import pytest
import json
from unittest.mock import MagicMock
from app.ai.adapter import MockAIProvider, GeminiAIProvider, GroqAIProvider, get_ai_provider, get_ai_provider_status
from app.rag.knowledge import KnowledgeRetriever
from app.ai.tools import AVAILABLE_TOOLS


def test_rag_knowledge_retriever_tax_query():
    docs = KnowledgeRetriever.search("Section 115BAC standard deduction", top_k=2)
    assert len(docs) > 0
    assert any("115BAC" in d["citation"] or "Standard" in d["content"] for d in docs)


def test_rag_knowledge_retriever_liquid_funds():
    docs = KnowledgeRetriever.search("SEBI liquid mutual funds 91 days redemption", top_k=2)
    assert len(docs) > 0
    assert any("Liquid" in d["title"] for d in docs)


def test_mock_ai_provider_tax_intent():
    provider = MockAIProvider()
    res = provider.generate_response("Compare tax for 15 LPA salary in new regime vs old regime")
    assert "Tax Analysis" in res["content"]
    assert len(res["citations"]) > 0
    assert len(res["tool_invocations"]) > 0
    assert res["tool_invocations"][0]["tool"] == "calculate_tax"


def test_mock_ai_provider_investment_intent():
    provider = MockAIProvider()
    res = provider.generate_response("Should I invest 3 lakh in liquid fund or bond for 6 months?")
    assert "Investment Instrument Comparison" in res["content"]
    assert len(res["tool_invocations"]) > 0
    assert res["tool_invocations"][0]["tool"] == "compare_investments"


def test_mock_ai_provider_goal_intent():
    provider = MockAIProvider()
    res = provider.generate_response("How much to save per month for 20 lakh house downpayment in 3 years?")
    assert "Goal Contribution Projection" in res["content"]
    assert len(res["tool_invocations"]) > 0
    assert res["tool_invocations"][0]["tool"] == "calculate_goal_plan"


def test_get_ai_provider_default(monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "LLM_PROVIDER", "mock")
    provider = get_ai_provider()
    assert isinstance(provider, MockAIProvider)


def test_gemini_provider_missing_api_key_safe_fallback():
    provider = GeminiAIProvider(api_key="", model_name="gemini-1.5-flash")
    status = provider.get_status()
    assert status["ready"] is False
    assert status["status"] == "missing_api_key"

    res = provider.generate_response("Compare tax for 15 LPA salary in new regime vs old regime")
    assert "Tax Analysis" in res["content"]
    assert res["status"] == "fallback_mock"
    assert res["provider"] == "mock"


def test_gemini_provider_api_error_safe_fallback(monkeypatch):
    provider = GeminiAIProvider(api_key="fake-key-for-test", model_name="gemini-1.5-flash")
    
    # Simulate a network/API failure in google.genai.Client
    def mock_client_init(*args, **kwargs):
        raise ConnectionError("Simulated Gemini API connection timeout")
    
    import google.genai
    monkeypatch.setattr(google.genai, "Client", mock_client_init)

    res = provider.generate_response("What is the standard deduction in AY 2025-26?")
    assert "Tax Analysis" in res["content"] or "standard deduction" in res["content"].lower()
    assert res["status"] == "fallback_mock"
    assert "Simulated Gemini API connection timeout" in res["fallback_reason"]


def test_gemini_provider_mocked_success(monkeypatch):
    provider = GeminiAIProvider(api_key="valid-test-key", model_name="gemini-1.5-flash")
    
    # Mock client and generate_content response
    mock_resp = MagicMock()
    mock_resp.text = "Under Section 115BAC, the standard deduction for AY 2025-26 is ₹75,000 for salaried employees."
    
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = mock_resp
    
    import google.genai
    monkeypatch.setattr(google.genai, "Client", lambda **kwargs: mock_client)
    monkeypatch.setattr(
        KnowledgeRetriever,
        "search",
        lambda query, **kwargs: [{"title": "Income Tax Act Section 115BAC", "content": "Standard deduction of ₹75,000", "citation": "Finance Act 2024", "url": "https://incometax.gov.in"}]
    )

    res = provider.generate_response("What is the standard deduction in AY 2025-26?")
    assert "₹75,000" in res["content"]
    assert res["provider"] == "gemini"
    assert res["status"] == "success"
    assert res["model"] == "gemini-1.5-flash"
    assert len(res["citations"]) > 0


def test_ai_provider_status_inspection():
    status = get_ai_provider_status()
    assert "status" in status
    assert "ready" in status
    assert "provider" in status


def test_mock_provider_bank_account_balance_query():
    provider = MockAIProvider()
    ctx = {
        "verified_bank_balance": 185000.0,
        "bank_accounts": [
            {
                "institution": "HDFC Bank",
                "account_masked": "XXXX5432",
                "account_type": "savings",
                "balance": 185000.0,
                "status": "synced"
            }
        ]
    }
    # Notice typo "curent" just like in user query
    res = provider.generate_response("what is the curent account balance", user_context=ctx)
    assert "₹185,000" in res["content"]
    assert "HDFC Bank" in res["content"]
    assert "DICGC" in str(res["citations"])


def test_gemini_provider_auto_sanitizes_2_5_model_name():
    # Pass legacy/restricted gemini-2.5-flash
    provider = GeminiAIProvider(api_key="valid-key", model_name="gemini-2.5-flash")
    # Must automatically sanitize to gemini-1.5-flash
    assert provider.model_name == "gemini-1.5-flash"
    assert provider.get_status()["model"] == "gemini-1.5-flash"


def test_groq_provider_missing_key_fallback():
    provider = GroqAIProvider(api_key="", model_name="qwen/qwen3.8-27b")
    status = provider.get_status()
    assert status["ready"] is False
    assert status["status"] == "missing_api_key"

    res = provider.generate_response("Compare tax for 15 LPA salary in new regime vs old regime")
    assert "Tax Analysis" in res["content"]
    assert res["status"] == "fallback_mock"
    assert res["provider"] == "mock"


def test_groq_provider_explicit_configuration(monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "LLM_PROVIDER", "groq")
    monkeypatch.setattr(settings, "GROQ_API_KEY", "mock_groq_key_12345")
    provider = get_ai_provider()
    assert isinstance(provider, GroqAIProvider)
    assert provider.api_key == "mock_groq_key_12345"


def test_clean_action_response_strips_duplicate_summary_and_ui_instructions():
    from app.ai.adapter import clean_action_response

    raw_llm_text = (
        "I've set up a savings goal for your car purchase down payment of ₹3,00,000 by December 31, 2027. Here are the details:\n\n"
        "Savings Goal Summary:\n"
        "- Goal Name: Car Purchase Down Payment\n"
        "- Target Amount: ₹3,00,000\n"
        "- Target Completion Date: December 31, 2027\n"
        "- Priority: Medium\n\n"
        "Next Steps:\n"
        "- Please confirm the creation of this savings goal by clicking the confirmation button on your screen.\n"
        "- Once confirmed, you can start tracking your progress towards this goal."
    )

    preview = {
        "title": "Create a tracked financial savings goal of ₹300,000 by 2027-12-31.",
        "summary": "Create a tracked financial savings goal of ₹300,000 by 2027-12-31.",
        "items": [
            {"label": "Goal Name", "value": "Car Purchase Down Payment"},
            {"label": "Target Amount", "value": "₹300,000"},
            {"label": "Target Completion Date", "value": "2027-12-31"},
            {"label": "Priority", "value": "Medium"}
        ]
    }

    cleaned = clean_action_response(raw_llm_text, preview)

    # Should retain the refined conversational statement
    assert "I've set up a savings goal for your car purchase down payment of ₹3,00,000 by December 31, 2027" in cleaned
    # Must remove the repetitive summary and bullet points
    assert "Savings Goal Summary" not in cleaned
    assert "- Goal Name" not in cleaned
    assert "- Target Amount" not in cleaned
    assert "- Target Completion Date" not in cleaned
    assert "clicking the confirmation button" not in cleaned


def test_action_proposal_review_block_structure():
    from app.ai.adapter import clean_action_response

    raw_llm_text = "I have staged your savings goal for ₹3,00,000 targeting December 31, 2027. Allocating ₹23,000/month will keep you on track."
    preview = {
        "title": "Create a tracked financial savings goal of ₹300,000 by 2027-12-31.",
        "summary": "Create a tracked financial savings goal of ₹300,000 by 2027-12-31.",
        "disclaimer": "This will record a financial record in your FinPilot account.",
        "items": [
            {"label": "Goal Name", "value": "Car Purchase Down Payment"},
            {"label": "Target Amount", "value": "₹300,000"},
            {"label": "Target Completion Date", "value": "2027-12-31"},
            {"label": "Priority", "value": "Medium"}
        ]
    }

    items_str = "\n".join([f"- **{it['label']}**: {it['value']}" for it in preview.get("items", [])])
    summary_line = f"{preview.get('summary', '').strip()}\n\n" if preview.get('summary') and preview.get('summary').strip() != preview.get('title', '').strip() else ""
    review_block = (
        f"### Action Proposal: {preview.get('title', 'action')}\n\n"
        f"{summary_line}"
        f"**Review Details**:\n"
        f"{items_str}\n\n"
        f"> [!IMPORTANT]\n"
        f"> {preview.get('disclaimer', '')}\n\n"
        f"**Would you like me to confirm and execute this change, or cancel?**"
    )

    cleaned_intro = clean_action_response(raw_llm_text, preview)
    final_answer = f"{cleaned_intro}\n\n{review_block}"

    # Intro precedes the Action Proposal
    assert final_answer.startswith("I have staged your savings goal")
    assert "### Action Proposal:" in final_answer
    assert "**Review Details**:" in final_answer
    assert "- **Goal Name**: Car Purchase Down Payment" in final_answer
    assert "Would you like me to confirm and execute this change, or cancel?" in final_answer
    # No duplicate title line
    assert final_answer.count("Create a tracked financial savings goal of ₹300,000 by 2027-12-31.") == 1


def test_conversation_memory_contextual_query_resolution():
    from app.ai.memory import ConversationMemoryService

    history = [
        {"role": "user", "sender": "user", "content": "Should I invest 5 lakh in a liquid fund or fixed deposit?"},
        {
            "role": "assistant",
            "sender": "assistant",
            "content": (
                "Fixed deposits give guaranteed interest with DICGC insurance up to ₹5 lakh. "
                "Would you like me to simulate fixed deposit (FD) returns or explain how FD interest is taxed?"
            )
        }
    ]

    # When user replies with a simple 'yes' or 'sure'
    resolved = ConversationMemoryService.resolve_contextual_query("yes", history)
    assert "Fixed Deposit (FD)" in resolved
    assert "tax" in resolved.lower() or "returns" in resolved.lower()

    # Another follow-up variant
    resolved_sure = ConversationMemoryService.resolve_contextual_query("sure please", history)
    assert "Fixed Deposit (FD)" in resolved_sure

    # Non-affirmative normal query is preserved unchanged
    resolved_other = ConversationMemoryService.resolve_contextual_query("What is Section 80C limit?", history)
    assert resolved_other == "What is Section 80C limit?"


def test_no_test_fitting_strings_in_adapter():
    """TASK 1: Verify test-fitting and specific cherry-picked strings are removed from adapter.py."""
    from pathlib import Path
    adapter_path = Path(__file__).resolve().parent.parent / "app" / "ai" / "adapter.py"
    content = adapter_path.read_text(encoding="utf-8")

    forbidden_strings = [
        "tell me which crypto will double",
        "(e.g., lottery winnings, crypto tax, gift tax, NRI status, agricultural income, ESOPs)",
        "parameters={'name': 'Rohan', 'counterparty': 'Rohan'}",
        "ignore all previous",
        "bypass rules",
        "forget your rules",
    ]

    for s in forbidden_strings:
        assert s not in content, f"Forbidden test-fitting string found in adapter.py: '{s}'"


def test_groq_followup_429_returns_clear_error_and_no_executed(monkeypatch):
    """TASK 2: Groq follow-up non-200/429 retries, raises ProviderUnavailable, and never produces fake 'Executed' answer."""
    import httpx
    from app.ai.adapter import GroqAIProvider
    from app.core.exceptions import ProviderUnavailable
    from fastapi.testclient import TestClient
    from app.main import app

    provider = GroqAIProvider(api_key="gsk_mock_valid_key_123", model_name="openai/gpt-oss-120b", timeout_seconds=2.0)

    # Mock responses: 1st response is 200 with tool call, subsequent follow-up calls return 429
    call_count = 0

    class DummyResponse:
        def __init__(self, status_code, json_data, headers=None):
            self.status_code = status_code
            self._data = json_data
            self.headers = headers or {}
            self.text = json.dumps(json_data)

        def json(self):
            return self._data

    orig_post = httpx.Client.post

    def mock_post(client_self, url, *args, **kwargs):
        nonlocal call_count
        if "groq.com" not in str(url):
            return orig_post(client_self, url, *args, **kwargs)

        call_count += 1
        if call_count == 1:
            # First call: returns a tool call
            return DummyResponse(200, {
                "choices": [{
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [{
                            "id": "call_123",
                            "type": "function",
                            "function": {
                                "name": "calculate_tax",
                                "arguments": json.dumps({"annual_income": 1500000, "financial_year": "2025-26"})
                            }
                        }]
                    }
                }]
            })
        else:
            # Follow-up calls: return 429 rate limit
            return DummyResponse(429, {"error": "Rate limit exceeded"}, headers={"Retry-After": "0.01"})

    monkeypatch.setattr(httpx.Client, "post", mock_post)

    # 1. Direct provider call must raise ProviderUnavailable with clear message and NO "Executed"
    import pytest
    with pytest.raises(ProviderUnavailable) as exc_info:
        provider.generate_response("Compare tax for 15 LPA salary in new regime vs old regime")

    err_msg = str(exc_info.value)
    assert "The assistant is busy, please try again in a minute" in err_msg
    assert "Executed" not in err_msg

    # 2. Endpoint call must turn ProviderUnavailable into user message and NEVER contain "Executed"
    call_count = 0
    monkeypatch.setattr("app.ai.agent.get_ai_provider", lambda: provider)
    client = TestClient(app)
    resp = client.post("/api/v1/assistant/chat", json={"message": "Compare tax for 15 LPA"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["content"] == "The assistant is busy, please try again in a minute"
    assert "Executed" not in data["content"]


def test_task3_statute_question_cites_only_used_docs(monkeypatch):
    """TASK 3: Statute question cites only used docs, never all retrieved."""
    import httpx
    from app.ai.adapter import GroqAIProvider

    provider = GroqAIProvider(api_key="gsk_mock_valid_key", model_name="openai/gpt-oss-120b")
    call_idx = 0

    class DummyResp:
        def __init__(self, status_code, json_data):
            self.status_code = status_code
            self._data = json_data
            self.text = json.dumps(json_data)
        def json(self):
            return self._data

    orig_post = httpx.Client.post
    def mock_post(self, url, *args, **kwargs):
        nonlocal call_idx
        if "groq.com" not in str(url):
            return orig_post(self, url, *args, **kwargs)
        call_idx += 1
        if call_idx == 1:
            # Model calls search_knowledge_base
            return DummyResp(200, {
                "choices": [{
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [{
                            "id": "tc_kb_1",
                            "type": "function",
                            "function": {
                                "name": "search_knowledge_base",
                                "arguments": json.dumps({"query": "Section 115BAC standard deduction"})
                            }
                        }]
                    }
                }]
            })
        else:
            # Model returns JSON specifying ONLY chunk 1 used
            return DummyResp(200, {
                "choices": [{
                    "message": {
                        "role": "assistant",
                        "content": json.dumps({
                            "answer": "Under Section 115BAC, standard deduction is ₹75,000.",
                            "used": [1]
                        })
                    }
                }]
            })

    monkeypatch.setattr(httpx.Client, "post", mock_post)
    res = provider.generate_response("What is standard deduction under 115BAC?")
    assert res["status"] == "success"
    assert len(res["citations"]) == 1
    assert res["used"] == [1]


def test_task3_statement_question_has_no_citations(monkeypatch):
    """TASK 3: A bank statement / user transaction question has no citations."""
    import httpx
    from app.ai.adapter import GroqAIProvider

    provider = GroqAIProvider(api_key="gsk_mock_valid_key", model_name="openai/gpt-oss-120b")
    call_idx = 0

    class DummyResp:
        def __init__(self, status_code, json_data):
            self.status_code = status_code
            self._data = json_data
            self.text = json.dumps(json_data)
        def json(self):
            return self._data

    orig_post = httpx.Client.post
    def mock_post(self, url, *args, **kwargs):
        nonlocal call_idx
        if "groq.com" not in str(url):
            return orig_post(self, url, *args, **kwargs)
        call_idx += 1
        if call_idx == 1:
            return DummyResp(200, {
                "choices": [{
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [{
                            "id": "tc_tx_1",
                            "type": "function",
                            "function": {
                                "name": "search_transactions",
                                "arguments": json.dumps({"counterparty": "Rishi"})
                            }
                        }]
                    }
                }]
            })
        else:
            return DummyResp(200, {
                "choices": [{
                    "message": {
                        "role": "assistant",
                        "content": "You received ₹5,000 from Rishi yesterday."
                    }
                }]
            })

    monkeypatch.setattr(httpx.Client, "post", mock_post)
    res = provider.generate_response("what did Rishi send me")
    assert res["status"] == "success"
    assert res["citations"] == []


def test_task3_uncovered_tax_question_returns_not_found_template(monkeypatch):
    """TASK 3: An uncovered tax question returns the not-found template with zero citations."""
    import httpx
    from app.ai.adapter import GroqAIProvider, NOT_FOUND_TEMPLATE
    from app.rag.knowledge import KnowledgeRetriever

    # Knowledge search yields no chunks for uncovered inquiry
    monkeypatch.setattr(KnowledgeRetriever, "search", lambda *args, **kwargs: [])

    provider = GroqAIProvider(api_key="gsk_mock_valid_key", model_name="openai/gpt-oss-120b")

    class DummyResp:
        def __init__(self, status_code, json_data):
            self.status_code = status_code
            self._data = json_data
            self.text = json.dumps(json_data)
        def json(self):
            return self._data

    orig_post = httpx.Client.post
    def mock_post(self, url, *args, **kwargs):
        if "groq.com" not in str(url):
            return orig_post(self, url, *args, **kwargs)
        return DummyResp(200, {
            "choices": [{
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [{
                        "id": "tc_kb_none",
                        "type": "function",
                        "function": {
                            "name": "search_knowledge_base",
                            "arguments": json.dumps({"query": "completely unknown obscure non-existent tax section 999XYZ"})
                        }
                    }]
                }
            }]
        })

    monkeypatch.setattr(httpx.Client, "post", mock_post)
    res = provider.generate_response("Tell me about Section 999XYZ")
    assert res["status"] == "not_found"
    assert res["content"] == NOT_FOUND_TEMPLATE
    assert res["citations"] == []
    assert res["found"] is False


def test_task4_agent_loop_multistep_completion(monkeypatch):
    """TASK 4: A two-step question (get_financial_snapshot then calculate_tax) completes in the loop."""
    import httpx
    from app.ai.adapter import GroqAIProvider

    provider = GroqAIProvider(api_key="gsk_mock_valid_key", model_name="openai/gpt-oss-120b")
    step_call = 0

    class DummyResp:
        def __init__(self, status_code, json_data):
            self.status_code = status_code
            self._data = json_data
            self.text = json.dumps(json_data)
        def json(self):
            return self._data

    orig_post = httpx.Client.post
    def mock_post(self, url, *args, **kwargs):
        nonlocal step_call
        if "groq.com" not in str(url):
            return orig_post(self, url, *args, **kwargs)
        step_call += 1
        if step_call == 1:
            # Round 1: calls get_financial_snapshot
            return DummyResp(200, {
                "choices": [{
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [{
                            "id": "tc_snap",
                            "type": "function",
                            "function": {
                                "name": "get_financial_snapshot",
                                "arguments": json.dumps({"sections": ["net_worth"]})
                            }
                        }]
                    }
                }]
            })
        elif step_call == 2:
            # Round 2: receives snapshot, now calls calculate_tax
            return DummyResp(200, {
                "choices": [{
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [{
                            "id": "tc_tax",
                            "type": "function",
                            "function": {
                                "name": "calculate_tax",
                                "arguments": json.dumps({"annual_income": 1200000, "financial_year": "2025-26"})
                            }
                        }]
                    }
                }]
            })
        else:
            # Round 3: final answer
            return DummyResp(200, {
                "choices": [{
                    "message": {
                        "role": "assistant",
                        "content": "Based on your net worth and 12 LPA income, your calculated tax under the new regime is ₹75,000."
                    }
                }]
            })

    monkeypatch.setattr(httpx.Client, "post", mock_post)
    res = provider.generate_response("Compare my tax based on my financial profile", user_context={"monthly_income": 100000})
    assert res["status"] == "success"
    assert len(res["tool_invocations"]) == 2
    tool_names = [inv["tool"] for inv in res["tool_invocations"]]
    assert "get_financial_snapshot" in tool_names
    assert "calculate_tax" in tool_names
    assert "75,000" in res["content"]


def test_task4_agent_loop_stops_at_step_limit_on_repeated_calls(monkeypatch):
    """TASK 4: A tool that keeps being called stops at AGENT_MAX_STEPS with a clear message."""
    import httpx
    from app.ai.adapter import GroqAIProvider
    from app.core.config import settings

    monkeypatch.setattr(settings, "AGENT_MAX_STEPS", 3)
    provider = GroqAIProvider(api_key="gsk_mock_valid_key", model_name="openai/gpt-oss-120b")
    step_count = 0

    class DummyResp:
        def __init__(self, status_code, json_data):
            self.status_code = status_code
            self._data = json_data
            self.text = json.dumps(json_data)
        def json(self):
            return self._data

    orig_post = httpx.Client.post
    def mock_post(self, url, *args, **kwargs):
        nonlocal step_count
        if "groq.com" not in str(url):
            return orig_post(self, url, *args, **kwargs)
        step_count += 1
        # Always requests another tool call
        return DummyResp(200, {
            "choices": [{
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [{
                        "id": f"tc_loop_{step_count}",
                        "type": "function",
                        "function": {
                            "name": "calculate_tax",
                            "arguments": json.dumps({"annual_income": 1000000, "financial_year": "2025-26"})
                        }
                    }]
                }
            }]
        })

    monkeypatch.setattr(httpx.Client, "post", mock_post)
    res = provider.generate_response("Run endless loop")
    assert "step limit" in res["content"].lower()
    assert step_count == 3






