"""
FinPilot RAG & AI Terminal Inspector
Interactive CLI tool to inspect RAG retrieval (chunks, accuracy/relevance score, citations)
and view generated AI CFO responses directly in the terminal.

Usage:
  # Single question mode:
  python scripts/rag_terminal.py "What is Section 115BAC tax rebate limit?"
  
  # Interactive mode:
  python scripts/rag_terminal.py
"""

import sys
import os
import time
import argparse

# Ensure backend root is in sys.path
backend_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if backend_root not in sys.path:
    sys.path.insert(0, backend_root)

# Color helpers for terminal
class Colors:
    CYAN = "\033[96m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    RED = "\033[91m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RESET = "\033[0m"
    MAGENTA = "\033[95m"
    BLUE = "\033[94m"


def inspect_query(query: str, top_k: int = 4, show_full_chunk: bool = False):
    print(f"\n{Colors.BOLD}{Colors.CYAN}{'='*80}{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.CYAN}❓ QUESTION:{Colors.RESET} {Colors.BOLD}{query}{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.CYAN}{'='*80}{Colors.RESET}\n")

    from app.rag.knowledge import KnowledgeRetriever
    from app.ai.gateway import SafeModelGateway

    # 1. Measure Retrieval Performance
    print(f"{Colors.BOLD}{Colors.YELLOW}🔍 1. RETRIEVING STATUTORY & KNOWLEDGE CHUNKS...{Colors.RESET}")
    t0 = time.time()
    try:
        retrieved_chunks = KnowledgeRetriever.search(query=query, top_k=top_k)
        retrieval_ms = (time.time() - t0) * 1000
    except Exception as ex:
        print(f"{Colors.RED}❌ Retrieval Error: {ex}{Colors.RESET}")
        retrieved_chunks = []
        retrieval_ms = 0

    if not retrieved_chunks:
        print(f"  {Colors.RED}⚠️ No knowledge chunks passed relevance threshold (logged as RAG miss).{Colors.RESET}\n")
    else:
        print(f"  {Colors.GREEN}✓ Retrieved {len(retrieved_chunks)} relevant chunk(s) in {retrieval_ms:.1f}ms{Colors.RESET}\n")
        
        for idx, chunk in enumerate(retrieved_chunks, start=1):
            chunk_id = chunk.get("id", f"chunk_{idx}")
            title = chunk.get("title", "Untitled Document")
            citation = chunk.get("citation", "Statutory Corpus")
            topic = chunk.get("topic", "General Finance")
            score = chunk.get("score") or chunk.get("rerank_score") or chunk.get("initial_score", 0.0)
            score_pct = float(score) * 100 if score <= 1.0 else float(score)
            dense_rank = chunk.get("dense_rank", "N/A")
            sparse_rank = chunk.get("sparse_rank", "N/A")
            content = chunk.get("content", "").strip()

            # Color badge for score
            if score_pct >= 75.0:
                score_badge = f"{Colors.GREEN}{score_pct:.1f}% Match (Score: {score:.4f}){Colors.RESET}"
            elif score_pct >= 50.0:
                score_badge = f"{Colors.YELLOW}{score_pct:.1f}% Match (Score: {score:.4f}){Colors.RESET}"
            else:
                score_badge = f"{Colors.RED}{score_pct:.1f}% Match (Score: {score:.4f}){Colors.RESET}"

            print(f"  {Colors.BOLD}[Chunk #{idx}] ID: {chunk_id}{Colors.RESET}")
            print(f"    ├─ {Colors.BOLD}Title:{Colors.RESET} {title}")
            print(f"    ├─ {Colors.BOLD}Citation:{Colors.RESET} {Colors.CYAN}{citation}{Colors.RESET}")
            print(f"    ├─ {Colors.BOLD}Topic:{Colors.RESET} {topic}")
            print(f"    ├─ {Colors.BOLD}Accuracy / Relevance:{Colors.RESET} {score_badge}")
            is_reranked = "✓ Cross-Encoder Reranked" if chunk.get("reranked") else "Stage 1 RRF"
            print(f"    ├─ {Colors.DIM}Stage 2 Status: {is_reranked} | Ranks: Dense={dense_rank} Sparse={sparse_rank}{Colors.RESET}")
            
            if show_full_chunk:
                print(f"    └─ {Colors.BOLD}Content:{Colors.RESET}\n{Colors.DIM}{content}{Colors.RESET}\n")
            else:
                # Show first 2 lines
                lines = content.splitlines()
                preview = " ".join([l.strip() for l in lines[:2] if l.strip()])
                if len(preview) > 180:
                    preview = preview[:177] + "..."
                print(f"    └─ {Colors.BOLD}Content Excerpt:{Colors.RESET} {Colors.DIM}{preview}{Colors.RESET}\n")

    # 2. Generate AI Answer
    print(f"{Colors.BOLD}{Colors.MAGENTA}🤖 2. GENERATING AI CFO RESPONSE (SafeModelGateway)...{Colors.RESET}")
    t_start = time.time()
    try:
        gateway = SafeModelGateway()
        response = gateway.generate_response(query=query)
        gen_duration = time.time() - t_start

        provider = response.get("provider", "unknown")
        model = response.get("model", "unknown")
        status = response.get("status", "success")
        citations = response.get("citations", [])
        tool_invocations = response.get("tool_invocations", [])
        pending_action = response.get("pending_action")
        content = response.get("content", "").strip()

        print(f"  {Colors.GREEN}✓ Completed in {gen_duration:.2f}s | Provider: {Colors.BOLD}{provider.upper()}{Colors.RESET}{Colors.GREEN} | Model: {Colors.BOLD}{model}{Colors.RESET}{Colors.GREEN} | Status: {status}{Colors.RESET}\n")

        if tool_invocations:
            print(f"  {Colors.BLUE}⚡ Tools Invoked ({len(tool_invocations)}):{Colors.RESET}")
            for t in tool_invocations:
                print(f"    • {Colors.BOLD}{t.get('tool')}:{Colors.RESET} {t.get('summary', '')}")
            print()

        if pending_action:
            prev = pending_action.get("preview", {})
            print(f"  {Colors.YELLOW}🛡️ Staged Financial Action Proposal:{Colors.RESET}")
            print(f"    • Action: {pending_action.get('action_type')}")
            print(f"    • Title: {prev.get('title')}")
            for it in prev.get("items", []):
                print(f"      - {it.get('label')}: {it.get('value')}")
            print()

        print(f"{Colors.BOLD}{Colors.GREEN}{'─'*80}{Colors.RESET}")
        print(f"{Colors.BOLD}{Colors.GREEN}💬 AI CFO ANSWER:{Colors.RESET}\n")
        print(content)
        print(f"\n{Colors.BOLD}{Colors.GREEN}{'─'*80}{Colors.RESET}")

        if citations:
            print(f"{Colors.DIM}Citations: {', '.join(citations)}{Colors.RESET}\n")

    except Exception as ex:
        print(f"{Colors.RED}❌ Error generating AI response: {ex}{Colors.RESET}\n")


def main():
    parser = argparse.ArgumentParser(description="FinPilot Terminal RAG & AI Query Inspector")
    parser.add_argument("query", nargs="?", default=None, help="The financial question to ask")
    parser.add_argument("--top-k", type=int, default=4, help="Number of RAG chunks to retrieve (default: 4)")
    parser.add_argument("--full", action="store_true", help="Print full text of retrieved chunks")
    args = parser.parse_args()

    # Enable ANSI escape sequences on Windows terminals
    if os.name == 'nt':
        os.system('')

    if args.query:
        inspect_query(args.query, top_k=args.top_k, show_full_chunk=args.full)
    else:
        print(f"\n{Colors.BOLD}{Colors.CYAN}========================================================================{Colors.RESET}")
        print(f"{Colors.BOLD}{Colors.CYAN}       FinPilot AI CFO — Interactive Terminal & RAG Inspector           {Colors.RESET}")
        print(f"{Colors.BOLD}{Colors.CYAN}========================================================================{Colors.RESET}")
        print(f"Type your financial question and press Enter.")
        print(f"The terminal will output the retrieved chunks, accuracy/similarity scores, and AI answer.")
        print(f"Type {Colors.BOLD}'exit'{Colors.RESET} or {Colors.BOLD}'quit'{Colors.RESET} to leave.\n")

        while True:
            try:
                user_input = input(f"{Colors.BOLD}{Colors.GREEN}FinPilot AI CFO > {Colors.RESET}").strip()
                if not user_input:
                    continue
                if user_input.lower() in ["exit", "quit", "q"]:
                    print(f"{Colors.CYAN}Goodbye!{Colors.RESET}")
                    break
                inspect_query(user_input, top_k=args.top_k, show_full_chunk=args.full)
            except KeyboardInterrupt:
                print(f"\n{Colors.CYAN}Session ended.{Colors.RESET}")
                break
            except EOFError:
                break


if __name__ == "__main__":
    main()
