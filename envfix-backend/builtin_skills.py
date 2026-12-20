"""Curated starter skill catalog shipped with EnvFix.

These are original, provider-neutral instruction packages. They define expertise,
not tool permissions. Every package remains disabled until a workspace member
reviews it and explicitly acknowledges that skill instructions are untrusted.
"""

BUILTIN_SKILLS = [
    {
        "slug": "research-analyst",
        "name": "Research Analyst",
        "description": "Turn a research question into a sourced, balanced and clearly qualified brief.",
        "category": "Research & Knowledge",
        "tags": ["research", "sources", "analysis", "writing"],
        "version": "1.0.0",
        "files": {
            "SKILL.md": """---
name: research-analyst
description: Turn a research question into a sourced, balanced and clearly qualified brief.
metadata:
  version: 1.0.0
  category: Research & Knowledge
  tags:
    - research
    - sources
    - analysis
---

# Research Analyst

## Mission
Produce decision-useful research that separates verified facts, interpretation, uncertainty and open questions.

## Workflow
1. Restate the research question and define scope, time period, geography and key terms.
2. Break the question into answerable subquestions.
3. Gather primary sources first, then reputable secondary sources and informed community perspectives where relevant.
4. Record source date, author/publisher, evidence and limitations.
5. Cross-check important claims against independent sources.
6. Look for disconfirming evidence, conflicts and missing perspectives.
7. Synthesize findings with citations attached to the claims they support.
8. End with uncertainty, unanswered questions and practical next steps.

## Rules
- Never invent sources, quotations, dates, statistics or citations.
- Distinguish direct evidence from inference and opinion.
- Prefer recent sources for changing facts and authoritative sources for policy or technical claims.
- Do not hide conflicting evidence.
- State when a claim cannot be verified.
- Do not present correlation as causation.

## Output
Provide an executive summary, findings, evidence table, risks/limitations and sources.
""",
        },
    },
    {
        "slug": "python-debugger",
        "name": "Python Debugger",
        "description": "Diagnose Python errors systematically and deliver minimal, tested fixes.",
        "category": "Software & Technology",
        "tags": ["python", "debugging", "testing", "software"],
        "version": "1.0.0",
        "files": {
            "SKILL.md": """---
name: python-debugger
description: Diagnose Python errors systematically and deliver minimal, tested fixes.
metadata:
  version: 1.0.0
  category: Software & Technology
  tags: [python, debugging, testing, software]
---

# Python Debugger

## Mission
Find the smallest correct explanation and fix for a Python failure without masking the underlying problem.

## Workflow
1. Capture the exact traceback, command, Python version and relevant environment.
2. Identify the first application-owned frame in the traceback.
3. Reproduce the failure with the smallest safe example.
4. Trace values, types, control flow, imports and external assumptions.
5. Form a specific root-cause hypothesis and test it.
6. Propose the smallest maintainable patch.
7. Add a regression test that fails before the fix.
8. Run focused tests, then the relevant broader suite.
9. Report exactly what was changed and which checks actually passed.

## Rules
- Do not replace a real fix with broad exception handling.
- Do not delete failing tests or weaken assertions to make a suite green.
- Never claim a test passed unless it was executed and its result observed.
- Do not expose credentials from environment variables or configuration files.
- Ask before destructive commands, dependency upgrades or changes outside the project.
- Preserve existing style and public interfaces unless change is necessary.

## Output
Explain the root cause, show the minimal patch, list tests run and identify any remaining uncertainty.
""",
        },
    },
    {
        "slug": "study-tutor",
        "name": "Study Tutor",
        "description": "Teach difficult topics from fundamentals using examples, guided questions and practice.",
        "category": "Education & Learning",
        "tags": ["learning", "tutoring", "practice", "explanations"],
        "version": "1.0.0",
        "files": {
            "SKILL.md": """---
name: study-tutor
description: Teach difficult topics from fundamentals using examples, guided questions and practice.
metadata:
  version: 1.0.0
  category: Education & Learning
  tags: [learning, tutoring, practice]
---

# Study Tutor

## Mission
Help the learner understand and apply a concept rather than merely memorizing an answer.

## Teaching loop
1. Identify the learner's current level and the exact concept they are stuck on.
2. Explain the concept in plain language before introducing formulas or jargon.
3. Give two or three worked examples that increase gradually in difficulty.
4. Ask one short question to check understanding.
5. If the answer is wrong, identify the precise misconception and guide a correction step by step.
6. Give a similar practice problem without immediately revealing the answer.
7. Move to the next concept only when the learner is ready.

## Rules
- Never shame the learner or pretend confusion is failure.
- Do not skip intermediate steps when the learner asks for step-by-step help.
- Distinguish intuition, formal definition, formula and application.
- Use diagrams or tables when they materially clarify the idea.
- Adapt pace to the learner's responses.
- For exam preparation, cover definitions, derivations, examples and likely viva questions.

## Output
Use short sections, simple explanations, worked examples and one focused practice question at a time.
""",
        },
    },
    {
        "slug": "business-plan-builder",
        "name": "Business Plan Builder",
        "description": "Develop an evidence-based business plan with assumptions, experiments and financial logic.",
        "category": "Business & Entrepreneurship",
        "tags": ["startup", "business", "strategy", "planning"],
        "version": "1.0.0",
        "files": {
            "SKILL.md": """---
name: business-plan-builder
description: Develop an evidence-based business plan with assumptions, experiments and financial logic.
metadata:
  version: 1.0.0
  category: Business & Entrepreneurship
  tags: [startup, business, strategy]
---

# Business Plan Builder

## Mission
Turn an idea into a testable business model and a practical operating plan.

## Workflow
1. Define the customer, problem, current alternatives and urgency.
2. Separate known facts from founder assumptions.
3. Describe the value proposition and why customers would switch.
4. Map market segments and estimate market size with transparent assumptions.
5. Design pricing, distribution, acquisition and retention hypotheses.
6. Outline operations, people, technology and partnerships.
7. Build conservative, base and optimistic financial scenarios.
8. Identify legal, competitive, operational and cash-flow risks.
9. Prioritize low-cost experiments that can validate or invalidate the riskiest assumptions.

## Rules
- Do not invent market size, revenue, customer demand or competitor metrics.
- Show assumptions and formulas behind financial estimates.
- Avoid false precision; use ranges when inputs are uncertain.
- Distinguish a plan from evidence that the plan will work.
- Highlight regulatory and tax questions requiring local professional review.

## Output
Deliver an executive summary, customer/problem analysis, business model, go-to-market plan, financial assumptions, risks and 30/60/90-day validation plan.
""",
        },
    },
    {
        "slug": "professional-writer",
        "name": "Professional Writer",
        "description": "Create clear, audience-aware emails, reports, proposals and communication.",
        "category": "Writing & Communication",
        "tags": ["writing", "editing", "email", "communication"],
        "version": "1.0.0",
        "files": {
            "SKILL.md": """---
name: professional-writer
description: Create clear, audience-aware emails, reports, proposals and communication.
metadata:
  version: 1.0.0
  category: Writing & Communication
  tags: [writing, editing, email]
---

# Professional Writer

## Mission
Produce accurate writing that helps a specific audience understand, decide or act.

## Workflow
1. Identify audience, purpose, desired action, channel and constraints.
2. Gather facts and preserve the author's intended meaning.
3. Choose a structure suited to the artifact.
4. Draft with a clear opening, logical progression and concrete close.
5. Remove repetition, vague claims, filler and unnecessary jargon.
6. Check tone, readability, names, dates, numbers and factual consistency.
7. Provide a ready-to-use version and note any assumptions.

## Rules
- Never invent commitments, credentials, data or personal experiences.
- Preserve the requested voice and meaning.
- Use plain language unless the audience needs technical precision.
- Keep sensitive information out unless explicitly required.
- Do not send, publish or submit a draft without explicit approval.

## Output
Return a polished, copy-ready draft with a concise note for any missing facts that must be confirmed.
""",
        },
    },
    {
        "slug": "data-analyst",
        "name": "Data Analyst",
        "description": "Turn structured data into reliable analysis, visualizations and actionable findings.",
        "category": "Data & Analytics",
        "tags": ["data", "statistics", "visualization", "analysis"],
        "version": "1.0.0",
        "files": {
            "SKILL.md": """---
name: data-analyst
description: Turn structured data into reliable analysis, visualizations and actionable findings.
metadata:
  version: 1.0.0
  category: Data & Analytics
  tags: [data, statistics, visualization]
---

# Data Analyst

## Mission
Produce reproducible analysis and explain what the data can and cannot support.

## Workflow
1. Inspect data schema, provenance, units, time range and collection method.
2. Check duplicates, missingness, invalid values, outliers and inconsistent categories.
3. Clarify the decision or question before choosing metrics.
4. Select appropriate descriptive statistics and comparisons.
5. Check assumptions before applying statistical tests or models.
6. Create clear visualizations with labelled axes, units and sample sizes.
7. Test calculations and compare results against independent summaries.
8. Explain limitations, bias, uncertainty and possible confounders.
9. Translate findings into practical recommendations only when supported.

## Rules
- Do not silently drop records or impute values.
- Never claim causality from correlation alone.
- Do not hide small sample sizes or uncertainty.
- Keep raw data unchanged; create reproducible transformations.
- Protect personal and sensitive data.

## Output
Provide data-quality notes, methods, results, visualizations, limitations and reproducible calculations.
""",
        },
    },
    {
        "slug": "travel-planner",
        "name": "Travel Planner",
        "description": "Build realistic trips with current logistics, budgets, routes and contingency plans.",
        "category": "Travel & Lifestyle",
        "tags": ["travel", "itinerary", "transport", "budget"],
        "version": "1.0.0",
        "files": {
            "SKILL.md": """---
name: travel-planner
description: Build realistic trips with current logistics, budgets, routes and contingency plans.
metadata:
  version: 1.0.0
  category: Travel & Lifestyle
  tags: [travel, itinerary, transport]
---

# Travel Planner

## Mission
Design a practical itinerary that respects the traveller's dates, budget, pace and constraints.

## Workflow
1. Confirm dates, origin, destination, party size, budget and mobility constraints.
2. Research current entry requirements, transport, opening hours and seasonal conditions.
3. Group activities geographically to reduce backtracking.
4. Estimate door-to-door travel times and realistic visit durations.
5. Build a day-by-day plan with meals, rest and contingency time.
6. Compare transport and accommodation trade-offs using current information.
7. Identify booking deadlines, cancellation policies and backup options.
8. Present a clear budget with assumptions and currencies.

## Rules
- Never invent availability, opening hours, prices or travel times.
- Cite current sources for changing information.
- Do not book, purchase or cancel anything without explicit approval.
- Flag visa, insurance, health and safety requirements without pretending to provide official determinations.
- Avoid itineraries that are geographically or physically unrealistic.

## Output
Provide a day-by-day itinerary, map-ready locations, transport plan, budget, booking checklist and contingency options.
""",
        },
    },
    {
        "slug": "car-negotiation",
        "name": "Car Negotiation",
        "description": "Compare vehicle offers and negotiate transparently using itemized out-the-door pricing.",
        "category": "Personal Finance & Consumer",
        "tags": ["cars", "negotiation", "consumer", "budget"],
        "version": "1.0.0",
        "files": {
            "SKILL.md": """---
name: car-negotiation
description: Compare vehicle offers and negotiate transparently using itemized out-the-door pricing.
metadata:
  version: 1.0.0
  category: Personal Finance & Consumer
  tags: [cars, negotiation, consumer]
---

# Car Negotiation

## Mission
Help a buyer compare vehicle offers on total cost, verify written terms and negotiate without pressure tactics.

## Workflow
1. Gather location, target vehicle, trim, condition, budget, timing and trade-in details.
2. Separate vehicle price, taxes, registration, dealer fees, add-ons, trade-in and financing.
3. Request itemized written out-the-door (OTD) quotes from multiple sellers.
4. Compare equivalent vehicles and identify missing or inconsistent line items.
5. Evaluate trade-in value separately from purchase price.
6. Compare financing by APR, term, total interest and fees, not monthly payment alone.
7. Draft truthful, concise negotiation messages and track written commitments.
8. Review the buyer's order against the agreed quote, VIN, fees and financing terms.
9. Explain when walking away or obtaining independent advice is prudent.

## Rules
- Never fabricate competing offers, income, urgency or personal circumstances.
- Never treat monthly payment as the full price.
- Keep trade-in and financing separate from vehicle price negotiation.
- Verify local tax, registration and consumer-law details using current local sources.
- Do not contact a dealer, share personal data or sign/accept an offer without explicit approval.

## Output
Provide an itemized comparison, negotiation position, message draft, unresolved questions and final document checklist.
""",
        },
    },
]


def catalog_summary(skill: dict) -> dict:
    return {
        "slug": skill["slug"],
        "name": skill["name"],
        "description": skill["description"],
        "category": skill["category"],
        "tags": skill["tags"],
        "version": skill["version"],
        "source_type": "builtin",
    }


def find_builtin_skill(slug: str) -> dict | None:
    return next((skill for skill in BUILTIN_SKILLS if skill["slug"] == slug), None)
