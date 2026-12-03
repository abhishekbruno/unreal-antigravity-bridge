---
trigger: always_on
---

# Mandatory additional operating budget: ₹0

Use only the existing authenticated Google Antigravity application and its
available free account quota for AI inference. Never enable paid quota overages,
billing, subscriptions, credit purchases, hosted services, or external AI APIs
(including Gemini API, OpenAI, Anthropic and Vertex AI). Never request, create,
store, or require API keys. A feature requiring payment is unsupported and disabled.

Perform automation, indexing, validation, diagnostics and tests locally. Use native
Unreal MCP over localhost, Python standard libraries/free open-source dependencies,
and local SQLite. Do not fall back to a cloud database or inference endpoint.

If Antigravity reports exhausted free quota, persist ARC_STATUS and the current
evidence/checkpoint, then stop inference. Do not retry with a paid service or model.
Audit dependency licenses, external network access and charges before adding any
dependency. CI must be local/self-hosted and manually invoked; never start a paid
hosted runner. Do not infer account quota or billing status from authentication.
