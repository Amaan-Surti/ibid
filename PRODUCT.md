# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

**Primary: postgraduate and PhD researchers** doing literature reviews and writing papers, theses and dissertations. They work in long desk sessions on a laptop or desktop, read many papers per question, care about rigour, and are accountable for every citation they put their name to (supervisors, reviewers, examiners and journals will check).

Secondary: undergraduate and master's students writing first papers and dissertations; faculty and supervisors writing grants and papers; industry R&D analysts (biotech/pharma/CRO) who need an audit trail. Design for the primary user; the others must not be blocked.

## Product Purpose

Ibid takes a research question from any field and produces evidence a researcher can build a paper on. A multi-agent pipeline searches scholarly databases, screens papers for relevance, extracts structured findings from each paper with a verbatim supporting quote, maps where studies agree and disagree, and (in development) drafts a literature-review section in which every sentence carries citations. A separate critic agent checks each stage, and code checks that every quote really appears in its source and every cited paper exists.

Success: a researcher trusts the output enough to start writing from it, and can trace any claim back to the exact source sentence in seconds.

## Positioning

Verification is the product. Elicit finds and extracts but does not draft; SciSpace drafts but users report fabricated references; Consensus counts votes without weighting evidence. Ibid's claim is that nothing reaches the user unchecked: every extracted value has a quote found verbatim in the paper, every citation is confirmed to exist, failures are shown rather than hidden, and the whole search is logged so it can be reproduced and reported (PRISMA-style counts).

The name is the old citation shorthand *ibid.* ("in the same place"): short, and a bit of an in-joke for academics. It points at the product's core idea, that every statement goes back to its source.

## Operating Context

- Used during a research project: the user enters a question, waits roughly 1–2 minutes while agents run (with a live trace), then reviews papers, extractions, synthesis and the critic's log; past runs are reopened from history.
- Results are worked with alongside reference managers (Zotero, Mendeley), Word/Overleaf and PDFs; exports to CSV/DOCX/LaTeX/BibTeX are planned.
- Sources: OpenAlex, Semantic Scholar, arXiv, PubMed, Europe PMC; open-access full text via Unpaywall later. No pirated sources (Sci-Hub/LibGen) — paywalled papers are reached through legal OA copies, preprints, the user's own institutional access and uploads.
- Built as a final-year Agentic AI course project at Navrachana University (Vadodara); will be demonstrated to evaluators and pitched as a product.

## Capabilities and Constraints

Built now: multi-source, all-domain retrieval with dedup and relevance screening; per-paper structured extraction with verbatim-quote verification; consensus/controversy synthesis; critic agent with retry loops that feed critique back to the agent; live agent trace; run history; per-run cost and token metrics.

Also built (Nov 2026):
- Projects with a Claude-style history rail. Review sizes: quick up to 20 papers, standard up to 35, comprehensive up to 80.
- A paper library that records every record identified and why it was kept or excluded. Reviewer include/exclude overrides. A live PRISMA 2020 diagram (SVG/PNG export).
- Adding papers by DOI/title/reference list/BibTeX/RIS/PDF, extra keyword searches, citation searching.
- Starting from the researcher's own manuscript (Word/PDF): references resolved, in-text citations linked.
- Extraction table with custom columns and CSV export. Open-access full text, PDF upload, "read in full", chat-with-paper.
- A manuscript editor for the whole paper: @-citations from the library, sentence checks against cited papers (edited sentences revert to unchecked), section drafting for introduction/literature review/discussion only, polish without new facts, and DOCX/LaTeX/Markdown export.

Terminology: papers are identified by citation keys (e.g. `Gao2023`); "extraction", "synthesis", "consensus", "controversy", "critic", "screening", "search log".

Constraints: React (Vite) frontend and FastAPI backend already exist; desktop-first; a run costs roughly $0.07–0.10 in LLM usage. Evidence is abstract-only until M4.

## Brand Commitments

- Name: **Ibid** (replaces the working names "Clinical Lit-to-Lab Agent" and "Veridraft").
- No logo, colours or fonts exist yet; the user delegated these decisions and wants the reasoning recorded because they need to be marketable.

## Evidence on Hand

- Real pipeline runs across three fields (computer science, economics/business, biomedical) with measured cost, time, critic outcomes and screening counts.
- No users, testimonials, customers, pricing or accuracy benchmarks exist yet. Do not fabricate them. Accuracy numbers come only from the M5 evaluation.

## Product Principles

1. **Show the source, always.** Any claim on screen is one interaction away from the sentence that supports it.
2. **Make failure visible.** Unverified quotes, rejected papers, unresolved critiques and failed searches are shown plainly, never smoothed over.
3. **Reproducible by default.** What was searched, where, and why each paper was kept or dropped is recorded and reviewable.
4. **The researcher stays the author.** Ibid drafts and checks; the user decides, edits and signs. Outputs disclose AI assistance.
5. **Calm under long sessions.** Built for hours of reading and judgement, not for a quick demo.
