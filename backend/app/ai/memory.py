import logging
import re
from typing import List, Dict, Any, Optional
from datetime import datetime, timezone
from sqlalchemy.orm import Session

from app.models.user import User
from app.models.agent import AgentMemory
from app.models.financial import ChatMessage

logger = logging.getLogger("finpilot.ai.memory")


class ConversationMemoryService:
    """
    Multi-layer conversation memory service:
    1. Active window: Recent chat turns from ChatMessage table.
    2. Preference memory: User-specific preferences (risk tolerance, tax regime, budget limits).
    3. Episodic memory: Summaries of concluded financial planning sessions.
    4. Entity resolution: Resolves pronouns and contextual follow-ups ("that loan", "increase it by 10%").
    All memory records are strictly isolated by user_id.
    """

    @classmethod
    def get_recent_messages(
        cls,
        user: Optional[User],
        db: Session,
        limit: int = 10,
        conversation_id: str = "default"
    ) -> List[Dict[str, str]]:
        if not user:
            return []
        past = db.query(ChatMessage).filter(
            ChatMessage.user_id == user.id
        ).order_by(ChatMessage.created_at.desc()).limit(limit).all()

        return [
            {
                "role": "assistant" if m.sender == "assistant" else "user",
                "sender": m.sender,
                "content": m.content
            }
            for m in reversed(past)
        ]

    @classmethod
    def resolve_contextual_query(cls, query: str, recent_history: List[Dict[str, str]]) -> str:
        """
        Resolves short, conversational follow-ups ('yes', 'sure', 'tell me more', 'explain that')
        against the immediate conversational context so that RAG retrieval, intent parsing,
        and LLM tool execution understand the user's intent.
        """
        q_clean = query.strip()
        q_lower = q_clean.lower().strip("?!., ")

        # Short affirmative or continuative follow-ups
        short_followup_patterns = [
            "yes", "yeah", "yep", "sure", "ok", "okay", "yes please", "sure please",
            "tell me more", "explain", "explain it", "explain this", "explain more",
            "simulate", "simulate it", "simulate this", "go ahead", "do it", "continue",
            "yes tell me", "yes explain", "yes simulate", "please explain", "what about that",
            "tell me", "details please", "more details", "yes do that", "yes i want to know",
            "know about it", "i want to know", "yes tell", "why not", "definitely"
        ]

        if not recent_history:
            return q_clean

        is_short_followup = q_lower in short_followup_patterns or (len(q_clean.split()) <= 4 and any(w in q_lower for w in ["yes", "sure", "more", "explain", "simulate", "know"]))

        if is_short_followup:
            last_assistant_msg = ""
            for msg in reversed(recent_history):
                role = msg.get("role") or msg.get("sender")
                if role == "assistant":
                    last_assistant_msg = msg.get("content", "")
                    break

            if last_assistant_msg:
                # 1. Specific financial instrument patterns
                if re.search(r"\b(?:fixed deposit|fd)\b", last_assistant_msg, re.IGNORECASE):
                    return f"Explain Fixed Deposit (FD) returns, interest rates, safety, DICGC guarantee, and tax rules in detail ({q_clean})"

                if re.search(r"\b(?:liquid mutual fund|liquid fund)\b", last_assistant_msg, re.IGNORECASE):
                    return f"Compare Liquid Mutual Funds vs Fixed Deposits with expected returns and tax treatment ({q_clean})"

                if re.search(r"\b(?:new tax regime|old regime|section 115bac|deductions?)\b", last_assistant_msg, re.IGNORECASE):
                    return f"Explain tax planning deductions, Section 80C, 80D, 24b, and regime comparison ({q_clean})"

                if re.search(r"\b(?:car|purchase|down payment|auto loan|emi)\b", last_assistant_msg, re.IGNORECASE):
                    return f"Simulate auto loan EMI and down payment savings goal ({q_clean})"

                if re.search(r"\b(?:emergency fund|runway)\b", last_assistant_msg, re.IGNORECASE):
                    return f"Explain emergency fund runway sizing and liquid fund allocation ({q_clean})"

                if re.search(r"\b(?:fire|retire|retirement|corpus)\b", last_assistant_msg, re.IGNORECASE):
                    return f"Calculate retirement corpus and monthly SIP required ({q_clean})"

                # 2. Extract offered topic from question sentences ending with '?'
                sentences = re.split(r"[.?!]\s+", last_assistant_msg)
                question_sentences = [s for s in sentences if "?" in s or "would you like" in s.lower()]
                if question_sentences:
                    last_q = question_sentences[-1].strip()
                    topic_clause = re.sub(r"(?i)^(?:would you like me to|would you like to|can i help you|do you want to)\s+", "", last_q).rstrip("?")
                    if len(topic_clause) > 5:
                        return f"{topic_clause.capitalize()} ({q_clean})"

        return q_clean

    @classmethod
    def set_user_preference(
        cls,
        user: User,
        key: str,
        value: str,
        db: Session,
        metadata: Optional[Dict[str, Any]] = None
    ) -> AgentMemory:
        mem = db.query(AgentMemory).filter(
            AgentMemory.user_id == user.id,
            AgentMemory.memory_type == "preference",
            AgentMemory.key == key
        ).first()

        now = datetime.now(timezone.utc)
        if mem:
            mem.value = value
            mem.metadata_json = metadata
            mem.updated_at = now
        else:
            mem = AgentMemory(
                user_id=user.id,
                memory_type="preference",
                key=key,
                value=value,
                metadata_json=metadata,
                created_at=now,
                updated_at=now
            )
            db.add(mem)

        db.commit()
        db.refresh(mem)
        return mem

    @classmethod
    def get_user_preferences(cls, user: Optional[User], db: Session) -> Dict[str, str]:
        if not user:
            return {}
        records = db.query(AgentMemory).filter(
            AgentMemory.user_id == user.id,
            AgentMemory.memory_type == "preference"
        ).all()
        return {r.key: r.value for r in records}

    @classmethod
    def track_last_entity(
        cls,
        user: User,
        entity_type: str,
        entity_name: str,
        metadata: Dict[str, Any],
        db: Session
    ):
        cls.set_user_preference(
            user=user,
            key=f"last_{entity_type}",
            value=entity_name,
            db=db,
            metadata=metadata
        )

    @classmethod
    def get_last_entity(cls, user: Optional[User], entity_type: str, db: Session) -> Optional[Dict[str, Any]]:
        if not user:
            return None
        mem = db.query(AgentMemory).filter(
            AgentMemory.user_id == user.id,
            AgentMemory.memory_type == "preference",
            AgentMemory.key == f"last_{entity_type}"
        ).first()
        if mem:
            return {
                "name": mem.value,
                "metadata": mem.metadata_json or {}
            }
        return None

    @classmethod
    def save_episodic_summary(
        cls,
        user: User,
        conversation_id: str,
        summary: str,
        db: Session,
        metadata: Optional[Dict[str, Any]] = None
    ) -> AgentMemory:
        now = datetime.now(timezone.utc)
        key = f"summary_{int(now.timestamp())}"
        mem = AgentMemory(
            user_id=user.id,
            conversation_id=conversation_id,
            memory_type="episodic_summary",
            key=key,
            value=summary,
            metadata_json=metadata,
            created_at=now,
            updated_at=now
        )
        db.add(mem)
        db.commit()
        db.refresh(mem)
        return mem

    @classmethod
    def clear_all_memory(cls, user: User, db: Session) -> int:
        count = db.query(AgentMemory).filter(AgentMemory.user_id == user.id).delete()
        db.commit()
        return count
