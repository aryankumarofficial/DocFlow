# ADR-0001: One workflow preset in a modular monolith

**Status:** Accepted for the starter design. Revisit after a second workflow or a measured runtime need.

## Context
DocFlow must be demonstrable on one lightweight service, retain a path to website integrations, and show reliable rules rather than a generic LLM wrapper.

## Decision
Use one FastAPI deployment, Postgres, and a templated UI. Keep extraction behind an adapter and checks deterministic. Configure event/rate facts in a versioned preset; keep rule logic in code. Separate automated check results from human review actions. Start with bounded synchronous work, and keep integrations outside the first milestone.

## Alternatives and tradeoffs
A multi-service/Django+FastAPI stack adds deployment friction before module load justifies it. A rules DSL and multi-tenant template builder assume reuse we haven't seen. A pure LLM validator lacks predictable evidence and decision consistency. Our approach is faster to test and explain, but slow scans, model latency, or a second independently scaled consumer may justify a queue or extracted service later.

## Revisit triggers
A second workflow with repeated entities, persistently long processing, materially different access rules, or an integrator asking for signed callbacks.
