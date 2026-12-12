> Design hypotheses from a research agent. The listed vendor links were not individually verified by that agent. Use the [product contract](05-product.md) for implementation.

# UX research · portable credential and recruiter workspace

Scope: reference patterns for [05-product.md](05-product.md) and the [HLD](rp4-architecture.md). Each recommendation names the pattern to adopt, where it applies and what to avoid. References are official product pages, cited for interaction patterns only. Do not copy their visual style or claim integration.

## Reference set

| Reference | Pattern worth borrowing | Applies to |
| --- | --- | --- |
| [Ashby](https://www.ashbyhq.com/) | Dense, calm recruiter tables. Saved filters, inline stage changes, keyboard-first review | Employer workspace, decision table |
| [Greenhouse](https://www.greenhouse.com/) | Structured scorecards tied to role attributes, interview kits, decision history | Role editor rubric, private interview notes |
| [Gem](https://www.gem.com/) | Pipeline counts beside filters, one-click drill-in from aggregate to person | Coverage summary, employer table |
| [Linear](https://linear.app/) | Single structured workspace, side drawer over list, command menu, quiet focus states | Evidence drawer, reviewer queue |
| [Plaid Link](https://plaid.com/docs/link/) | Consent modal: who is asking, what data, why, then connect one source at a time with clear failure and retry | Candidate source authorization |
| [Stripe Identity](https://stripe.com/identity) / [Persona](https://withpersona.com/) | Short identity step requested only when needed, explicit purpose and retention copy | Approve to identity request |
| [Checkr](https://checkr.com/) | Candidate-facing status page with plain-language stages and dispute action | Candidate collection status, correction request |
| [Credly](https://info.credly.com/) | Shareable credential page: issuer, date, criteria, evidence and verify link above the fold | Verification card |
| [HackerRank](https://www.hackerrank.com/) / [CoderPad](https://coderpad.io/) / [Karat](https://karat.com/) | Skill-level report with test evidence and session replay, integrity flags separated from score | Evidence timeline, integrity findings |
| [DigiLocker](https://www.digilocker.gov.in/) | Issued-document model: issuer is visible, document is pulled with consent, verification is independent of the holder | Candidate wallet, public verification |
| [Sahamati Account Aggregator](https://sahamati.org.in/) / [Setu](https://setu.co/) | Consent artefact with purpose, data types, duration, recipient and revoke, listed in a consent history | Sharing, reveal grants, revoke |
| [Darwinbox](https://darwinbox.com/) / [Keka](https://www.keka.com/) / [Zoho Recruit](https://www.zoho.com/recruit/) | Indian enterprise expectations: approval trails, role-based access, bulk actions, mobile-usable recruiter views | Decision history, reviewer permissions |
| [Mercer Mettl](https://mettl.com/) / [HackerEarth](https://www.hackerearth.com/) | Proctoring and integrity summaries presented as findings with evidence, not verdicts | Integrity findings, review queue |
| [Razorpay Blade](https://blade.razorpay.com/) | Indian product design system with accessible tokens, tables and status badges | Component and token baseline |
| [Bhashini](https://bhashini.gov.in/) | Government Indic language stack; optional per HLD | Hindi templates, not a dependency |
| [W3C VC Data Model 2.0](https://www.w3.org/TR/vc-data-model-2.0/) / [IETF SD-JWT](https://www.rfc-editor.org/rfc/rfc9901.html) | Vocabulary for issuer, holder, verifier and selective disclosure | Copy and verification labels |

## Recommendations

### Candidate invitation and consent

1. Use a Plaid-style consent sequence on one page: employer and role, purpose, requested data types, retention, who sees what, then Continue. Show the same facts again on the final collect button label, e.g. "Collect 3 sources for Acme · Full-stack".
2. List detected sources as rows with a checkbox, source name, data scope and status. Authorize each source independently. Deselecting a row means zero reads, and copy should say so.
3. Model each grant as a consent record in the style of the Account Aggregator: purpose, data, recipient, expiry, created date and a Revoke control. Keep every grant in one consent history list.
4. Status uses Checkr-style plain stages: Waiting, Collecting, Finished, Incomplete (reason), Retry available. Never show a percentage unless it is measured from real batch progress.
5. Restore completed rows after reload from the server batch. Show "Saved" with a timestamp, not a spinner.

### Role editor

6. Use a Greenhouse-style attribute rubric: JD clause on the left, skill rows on the right with weight, lock and required evidence. Selecting a row highlights its clause. Show a sticky total that turns into a blocking error unless it is 100.
7. Make publish explicit and versioned: "Publish v3". Show a diff of weights against the last version before confirming. Earlier versions are read-only.
8. On phones, use three steps (JD, skills, review) with the total visible on every step.

### Employer workspace

9. Use an Ashby/Linear table with a side drawer: pseudonymous application ID, score or incomplete range, coverage bar with a numeric label, strength, distinctions, decision. Use tabular numerals and right-aligned numbers.
10. Filters cover skill, required evidence and cutoff only. Show counts beside each filter as Gem does. Do not offer name, institution or source filters, and do not leave disabled placeholders for them.
11. Missing evidence is its own state ("Unknown, not collected"). Do not show it as zero, grey it out or rank it as the worst result.
12. The drawer opens on row click or Enter, keeps the list scroll position and has a stable URL for back/reload.
13. Approve, Waitlist and Reject are segmented controls with an undo toast and a visible history line ("Approved by R. Iyer · 13 Dec 14:02"). Approve offers "Request identity" as a separate secondary action and never auto-reveals.
14. Interview notes sit in a clearly labelled private panel ("Visible to Acme hiring team only"). Endorsements use a separate composer that previews the exact candidate-visible text.

### Evidence and review

15. Show evidence as a vertical timeline per skill: claim, observations with event references, counterevidence and limitations. Integrity findings go in a separate section with a reason code and an alternative explanation, as HackerRank and Mettl separate them from scores.
16. The reviewer queue works like a Linear triage inbox: one item at a time, the unresolved question first, the alternatives, and evidence links. The decision requires a rationale. Use j/k keyboard navigation and give every key a visible button equivalent.
17. Pending and flagged items carry a text status and no positive endorsement styling.

### Sharing and verification

18. The share builder starts blind, with fields as checkboxes and a live preview labelled "What Acme will see". Recipient and expiry are required. Add one sentence of copy: "Recipients can keep anything they have already seen."
19. Follow the Credly/DigiLocker layout for the verification card. Above the fold show issuer, issue date, role version and two separate indicators: "Signature valid" and "Evidence assessment: Clear / Uncertain / Flagged". Below them list skill evidence, limitations and disclosed fields.
20. When verification is invalid or revoked, replace the trusted content entirely with a red, text-labelled state that gives the reason and the check time. Never leave the old claims visible beneath a banner.
21. Put the EN/हिन्दी switch in the card header. Keep the URL stable and the language in a query parameter so links stay shareable. Test Devanagari line height and wrapping at 390 px.
22. Optimise for the 60-second verifier: no signup, no dashboard chrome, a one-line explanation of what a signature proves and what it does not.

### PDF export

23. The PDF mirrors the verification card's order: issuer, date, role version, skills, limitations, QR to the verify URL. Name files generically (`credential-<random-card-id>.pdf`). Before download, show "This copy cannot be withdrawn later."

### Indian enterprise fit

24. Hindi is a first-class layout, not a translation afterthought. Use Noto Sans/Serif Devanagari with matched x-height, avoid all-caps labels and allow 30–40% text expansion.
25. Recruiter screens must work on mid-range Android at 390 px. On phones the table collapses to cards with the same fields in the same order. Keep the JS payload small.
26. Show actor and timestamp on every decision and grant (Darwinbox/Keka audit expectations). Use the IST format `13 Dec 2026, 14:02 IST` and keep stored times in UTC.
27. Use Indian digit grouping only for counts if needed. Show scores as `72 / 100`.

### Visual system (aligns with 05 visual language)

28. Base tokens on the 05 palette and map semantic state to text plus colour: green Clear, amber Uncertain, red Flagged/Invalid. Burnt orange is for primary emphasis only, never a state.
29. Use one outline icon set ([Lucide](https://lucide.dev/) fits Tailwind), 4–6 px radii, 1 px hairlines and no shadows except on the drawer and modals.
30. Use the serif only for credential titles and the issuer name. Use the sans with tabular numerals for all tables and data.

## Avoid

- Chat-first assistants, AI-generated "insights" panels or confidence percentages without measurement.
- Fake progress bars, placeholder connectors and "coming soon" integrations shown as available.
- Grids of floating dashboard cards, glass effects, decorative gradients and texture behind text.
- Ranking candidates by a single opaque number with no coverage beside it.

## Limitations

The references were chosen from public product pages for their interaction patterns. No vendor UI was inspected inside an authenticated account for this note, and none of these products is integrated.
