# counselling_llm.py
"""
Counselling LLM module (soft-RAG, no clarifying questions)

Purpose:
- Handle the "Counselling" intent with an empathetic, structured guidance flow.
- Accept optional knowledge:
    (a) placements_snippets: structured records from a "placements record" index
    (b) knowledge_chunks: short text chunks from Azure AI Search (optional)
- Let the LLM decide whether to use the provided knowledge (soft-RAG).

Usage:
    from counselling_llm import CounsellingLLM, CounsellingInput

    llm = CounsellingLLM()  # reuses your AzureAIService (agent + threads)
    thread_id = llm.ensure_thread()

    response = llm.generate(
        thread_id=thread_id,
        payload=CounsellingInput(
            user_query="BBA vs B.Com for analytics roles, budget <= 2L, prefer Noida.",
            campus="Noida Campus",
            intent_confidence=0.92,
            student_profile={"budgetINR": 200000, "location": "Delhi NCR"},
            placements_snippets=[
                {"program": "BBA", "year": 2024, "avg_ctc": "₹7.2 LPA", "top_recruiters": ["Co. A", "Co. B"]},
                {"program": "B.Com", "year": 2024, "avg_ctc": "₹6.5 LPA", "top_recruiters": ["Co. C"]},
            ],
            knowledge_chunks=[
                "BBA eligibility: 10+2 with min 60% (Non-sponsored).",
                "B.Com emphasizes accounting, taxation, finance fundamentals."
            ],
        ),
        allow_ignore_knowledge=True,  # soft-RAG behaviour
        max_options=10                # up to 10 suggested options
    )
"""
from __future__ import annotations
import time
import logging
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any
from openai import AzureOpenAI

logger = logging.getLogger("amity_timing")


# -----------------------------
# Data structures
# -----------------------------
@dataclass
class CounsellingInput:
    user_query: str
    campus: str
    intent_confidence: Optional[float] = None
    student_profile: Dict[str, Any] = field(default_factory=dict)
    placements_snippets: List[Dict[str, Any]] = field(default_factory=list)
    knowledge_chunks: List[str] = field(default_factory=list)
    program_list: List[str] = field(default_factory=list)

# -----------------------------
# Utilities
# -----------------------------
def _format_placements_markdown(snips: List[Dict[str, Any]], max_recruiters: int = 3, max_items: int = 3) -> str:
    """Turn structured placement snippets into compact markdown (optimized for speed)."""
    if not snips:
        return "No structured placement records were provided."
    out = []
    for i, s in enumerate(snips[:max_items], start=1):
        program = s.get("program") or s.get("course") or s.get("program_name") or "Program"
        year = s.get("year", "—")
        avg_ctc = s.get("avg_ctc") or s.get("average_ctc") or s.get("avg") or "—"
        median_ctc = s.get("median_ctc", "—")
        max_ctc = s.get("max_ctc", "—")
        recs = s.get("top_recruiters") or s.get("recruiters") or []
        notes = s.get("notes") or s.get("highlights") or ""
        recs_show = ", ".join(list(map(str, recs))[:max_recruiters]) if isinstance(recs, (list, tuple)) else str(recs)

        block = [
            f"**{i}. {program}** (Year: {year})",
            f"- Avg CTC: {avg_ctc}" + (f" | Median: {median_ctc}" if median_ctc != '—' else "") + (f" | Max: {max_ctc}" if max_ctc != '—' else ""),
            f"- Top Recruiters: {recs_show}" if recs_show else "- Top Recruiters: —",
        ]
        if notes:
            block.append(f"- Notes: {notes}")
        out.append("\n".join(block))
    return "\n\n".join(out)


def _format_kb_chunks(chunks: List[str], max_chunks: int = 4, max_chars: int = 3000) -> str:
    """Concatenate KB chunks with simple guards (optimized for speed)."""
    if not chunks:
        return "No additional knowledge chunks were provided."
    buf, total = [], 0
    for i, c in enumerate(chunks[:max_chunks], start=1):
        c = (c or "").strip()
        if not c:
            continue
        if total + len(c) > max_chars:
            break
        buf.append(f"--- KB Chunk {i} ---\n{c}")
        total += len(c)
    return "\n\n".join(buf) if buf else "No additional knowledge chunks were provided."


def _format_student_profile(p: Dict[str, Any]) -> str:
    if not p:
        return "No explicit student constraints/preferences provided."
    return "\n".join(f"- {k}: {v}" for k, v in p.items())


# -----------------------------
# Core LLM wrapper
# -----------------------------
class CounsellingLLM:
    """
    Counselling soft-RAG wrapper.
    Requires an object `azure_ai` that provides:
      - create_thread(agent_id=None) -> str|None
      - send_message(content, thread_id, campus_context=None, use_tools=False) -> str
    """

    def __init__(self, azure_ai: Any):
        # Make azure_ai required (DI)
        self.azure_ai = azure_ai
        logger.info(f"✅ CounsellingLLM initialized with AzureOpenAI backend")

    def ensure_thread(self, agent_id: Optional[str] = None) -> Optional[str]:
        return self.azure_ai.create_thread(agent_id=agent_id)

    def generate(
        self,
        *,
        thread_id: Optional[str],
        payload: CounsellingInput,
        allow_ignore_knowledge: bool = True,
        max_options: int = 10
    ) -> str:
        """
        Produce the counselling response.

        Parameters:
            thread_id: existing thread (recommended). If None, a new thread is created.
            payload: CounsellingInput with user query and optional knowledge.
            allow_ignore_knowledge: if True, instructs the LLM that KB/placements are optional (soft-RAG).
            max_options: target number of program options to suggest.

        Returns:
            Assistant message text.
        """
        if not thread_id:
            thread_id = self.ensure_thread()

        # Build sections
        placements_md = _format_placements_markdown(payload.placements_snippets)
        kb_md = _format_kb_chunks(payload.knowledge_chunks)
        profile_md = _format_student_profile(payload.student_profile)
        program_list_md = ", ".join(payload.program_list) if payload.program_list else "No program list provided."

        # Soft-RAG rule
        use_rule = (
            "You MAY use the reference knowledge if it clearly improves factual accuracy "
            "(such as fees, eligibility, curriculum structure, placements, or outcomes). "
            "If the reference data is outdated, irrelevant, or appears to conflict with "
            "standard university counselling norms, you may ignore it and proceed with "
            "sound academic and career counselling judgment aligned with university policy."
        ) if allow_ignore_knowledge else (
            "Use the reference knowledge provided below whenever it is relevant to improve "
            "accuracy and reliability. If you detect any conflicts or inconsistencies, "
            "briefly acknowledge them and proceed carefully using well-established "
            "counselling principles."
        )


        # Counselling role instructions (concise for speed)
        counselling_rules = f"""
        You are a professional university admissions and career counselling assistant.

        Your role is to guide the student thoughtfully and responsibly, combining:
        - Academic counselling (program fit, prerequisites, learning outcomes)
        - Career counselling (industry relevance, placements, long-term prospects)
        - Student-centric guidance (clarity, reassurance, and actionable direction)

        Guidelines:
        - Acknowledge the student's query with empathy and clarity.
        - Recommend up to {max_options} suitable academic program options.
        - For each option, provide a short but meaningful justification covering:
          • Why the program fits the student's query or intent  
          • Key academic or career advantages  
          • Typical outcomes (higher studies, roles, industries) where relevant
        - Include a clear action plan with 2-3 concrete next steps the student can take.
        - Responses may be moderately detailed if it helps the student understand better.
        - {use_rule}
        - Do NOT ask clarifying questions or request additional information.
        """

        # Campus context (same wording used by ConversationService)
        campus_context = self._get_campus_context(payload.campus)

        # Compose final message
        user_q = payload.user_query
        intent_info = f"(intent_confidence={payload.intent_confidence})" if payload.intent_confidence is not None else ""

        message = f"""
        Campus: {payload.campus}
        
        Student Query:
        {user_q}
        {intent_info}
        
        [RELATED PROGRAMS LIST]
        Available programs that might be relevant:
        {program_list_md}
        
        [REFERENCE DATA - Use if Helpful]
        Placements Information:
        {placements_md}
        
        Knowledge Base:
        {kb_md}
        
        [COUNSELLING INSTRUCTIONS]
        {counselling_rules}
        
        Response Structure:
        1. Brief acknowledgement and understanding of the student's concern or goal
        2. Up to {max_options} recommended program options with justification
        3. A short action plan (2-3 bullets) to guide the student's next steps
        """

        # ========== EXTENSIVE DEBUG LOGGING ==========
        logger.info(f"\n{'='*80}")
        logger.info(f"📝 [COUNSELLING DEBUG] max_options parameter: {max_options}")
        logger.info(f"📝 [COUNSELLING DEBUG] User query: '{user_q}'")
        logger.info(f"📝 [COUNSELLING DEBUG] KB chunks count: {len(payload.knowledge_chunks)}")
        logger.info(f"📝 [COUNSELLING DEBUG] Placements snippets count: {len(payload.placements_snippets)}")
        logger.info(f"📝 [COUNSELLING DEBUG] Total message length: {len(message)} chars")
        logger.info(f"📝 [COUNSELLING DEBUG] Counselling rules snippet (first 200 chars):")
        logger.info(f"📝 [COUNSELLING DEBUG] Full message being sent to agent:\n{message}")

        logger.info(f"   {counselling_rules[:200]}...")
        logger.info(f"{'='*80}\n")

        # Use AzureOpenAI via azure_ai.send_message()
        response_text = self.azure_ai.send_message(
            content=message,
            thread_id=thread_id,
            campus_context=campus_context,
            use_tools=False,
        )
        
        # ========== RESPONSE DEBUG LOGGING ==========
        logger.info(f"\n{'='*80}")
        logger.info(f"📤 [COUNSELLING DEBUG] Response length: {len(response_text) if response_text else 0} chars")
        logger.info(f"📤 [COUNSELLING DEBUG] Response preview (first 500 chars):")
        logger.info(f"   {response_text[:500] if response_text else 'EMPTY'}...")
        logger.info(f"{'='*80}\n")
        
        return response_text or "I'm sorry, I couldn't generate counselling guidance right now."

    # Keep campus context consistent with ConversationService
    def _get_campus_context(self, campus: str) -> str:
        campus_info = {
            "Noida": "Amity University Noida (NOIDA). Established: 2005. Specialties: Engineering, Management, Law, Media.",
            "Lucknow": "Amity University Lucknow (LUCKNOW). Established: 2004. Specialties: Engineering, Management, Law, Communication.",
            "Jaipur": "Amity University Jaipur (JAIPUR). Established: 2008. Specialties: Engineering, Hospitality, Architecture.",
            "Gurgaon": "Amity University Gurgaon (GURGAON). Established: 2010. Specialties: Engineering, Medical, Management.",
            "Gwalior": "Amity University Gwalior (GWALIOR). Established: 2010. Specialties: Engineering, Law, Management.",
            "Mumbai": "Amity University Mumbai (MUMBAI). Established: 2014. Specialties: Engineering, Design, Management.",
            "Raipur": "Amity University Raipur (RAIPUR). Established: 2014. Specialties: Engineering, Law, Management.",
            "Kolkata": "Amity University Kolkata (KOLKATA). Established: 2015. Specialties: Engineering, Management, Arts.",
            "Ranchi": "Amity University Ranchi (RANCHI). Established: 2016. Specialties: Engineering, Agriculture, Biotechnology.",
            "Patna": "Amity University Patna (PATNA). Established: 2017. Specialties: Engineering, Management, Law.",
        }
        
        info = campus_info.get(campus)
        return f"\n\n[CONTEXT: User is inquiring about {info}]" if info else ""
