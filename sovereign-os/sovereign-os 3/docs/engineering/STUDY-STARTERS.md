# Study starters work package

Baseline: `f8457a468d820cac9d158b1accf584f85772213e`. Tier 1, local candidate. Part of the operational-interface track in ROADMAP §H; this is an implementation contract, not another roadmap.

## Requirement and scope

Make a non-sensitive study conversation easier to start through six visible, editable questions: explanation, Socratic inquiry, guided solution, independent practice, challenge, and source synthesis. The first four express Collaborate/Train, challenge expresses Challenge, and synthesis expresses Collaborate. These are prompt suggestions, not an implemented Cognitive Governor, automatic mode switching, or a guarantee of model teaching quality. Automate and Silence confer no new behavior here.

Use the existing browser application. A collapsed native disclosure beside the composer exposes keyboard-operable buttons. Choosing one fills an empty composer and selects its topic placeholder. A nonempty draft, including whitespace, is preserved. Pending turns disable the buttons. A starter never submits, changes the provider, alters context, or adds hidden instructions. The complete edited question follows the existing Context Compiler and exact-preview approval path.

Affected paths: `src/sovereign/static/{index.html,app.js,style.css}`, `tests/browser/test_chat_ui.py`, and this contract. No new dependency, schema, persistence, backend endpoint, policy version, source ingestion, math renderer, or provider integration.

## Acceptance and failure checks

- Each starter inserts its complete text and focuses/selects the editable topic, without any HTTP request or provider invocation.
- Existing drafts are preserved, and refusal is announced without losing text.
- Every starter is ordinary user input: the preview contains the edited message and the recording provider receives exactly the previewed messages only after approval.
- Pending previews prevent starter insertion; cancellation restores normal use.
- Keyboard activation works. At a 390 px viewport controls remain usable without horizontal overflow.
- Reload retains neither the draft nor a hidden study preference.
- Existing conversation, invalidation, adversarial, policy, and retrieval checks remain unchanged and pass.

## Limits and rollback

Synthetic fixtures only for verification. Real pedagogical quality, mathematical typesetting, live-provider compatibility and accepted threshold-2 use are not established by these UI checks. Local evidence mode is not a tutor. The Security Gate stays NOT PASSED. Existing post-merge conversation safety concerns PM-1/PM-2 have their own candidate branch and independent review gate; these starters do not repair them.

Rollback is reverting this UI-only commit; no data migration is needed. Review remains tied to the exact candidate commit. Founder merge approval is separate.
