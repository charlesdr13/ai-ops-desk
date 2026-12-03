# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Founder first: a non-technical founder or operator hiring a freelance "AI Solutions Builder (Chatbots, AI Agents & Automations)". They land from a job post or a proposal link, give it seconds, and decide whether to reach out. Second: a technical hiring lead who wants to check how it is built (routing, approval gate, cost and latency per AI call), one click deeper.

## Product Purpose

A working AI operations desk for a small service business, built as the builder's portfolio piece. Success: a visitor who has never seen it can say within 10 seconds what the builder makes, that real AI is doing real work right now, and how to hire them, then tries the desk and sees a request routed, drafted, approved and answered in about 15 seconds.

## Positioning

It is not a mockup or a video: every AI step runs live on a real model (DeepSeek via OpenGateway) with its tokens, cost and latency shown, and anything that changes data waits for a human approval. The visitor operates it themselves.

## Operating Context

Public demo with no login. Data resets every 6 hours, nothing is really sent, AI spend is capped per day and per visitor. Visitors arrive on desktop or phone, often from a proposal link.

## Capabilities and Constraints

- Modules (all must keep working): AI desk (router, agents, approval gate), reply inbox with AI drafts, lead enrichment, docs chatbot, follow-up sequences, daily reports, approvals.
- Plain static HTML/CSS/vanilla JS served by FastAPI; no build step, no new dependencies. app.html is a shell that loads module pages in an iframe; index.html is Charles's portfolio home with the Desk embedded live.
- Live usage strip from `GET /api/llm/stats` (model, calls, cost today, cap).
- The hire link is one value, used everywhere.
- Open: real booking/profile URL for the hire link (Charles to provide; placeholder github.com/charlesdr13 until then).

## Brand Commitments

Personal portfolio of Charles (github.com/charlesdr13). No employer or client names anywhere in the repo. Bundled fonts Open Sauce Sans and Bebas Neue (OFL) match his CharlesDevFolio2.0 site; the home page is that portfolio.

Standing preference (Charles, 2026-12-01): a modern, polished product dashboard, not a metaphor world. Craft bar: Linear. Dark by default with a light theme switch.

## Evidence on Hand

- The live demo itself: real model, real per-call cost and latency, measured path (first AI step about 2.8s, answer about 14s).
- Past client work: Charles has some and will send it; until it arrives, no case studies, logos, testimonials or client numbers may appear.

## Product Principles

1. Prove, don't claim: the running system is the pitch.
2. Show the machinery: model, tokens, cost and time on every AI step.
3. Humans approve anything that changes data.
4. One obvious way to hire, on every screen.

## Accessibility & Inclusion

WCAG AA contrast, visible focus, keyboard-usable, respects reduced motion, works at 390px wide.
