# ADR-0002 Payment-reference claim ownership

**Status** Accepted for M2.2.

Existing submissions have an extracted reference and evidence, with no provider field. The training preset uses one server-configured synthetic namespace. Backfilling historical submissions into that namespace ensures the first new use of a saved reference can be checked immediately.

Choose one owner per workspace, namespace, and exact reference. An external registration ID identifies that owner within the workspace. For pre-existing collisions, select the oldest submission by stored creation time and then ascending submission ID. A legacy submission that lost the tie keeps its saved result. A new attempt from its registration is still flagged when it uses the owner's reference.

A unique Postgres key gives simultaneous intake attempts a single owner. Querying saved results before intake would allow both concurrent requests to pass unless paired with additional locking. A separate claim table also keeps the chosen owner stable while preserving historical outcomes and review decisions.

The ownership rule reflects intake order and only supports a paperwork check. Revisit the namespace model when the application has a trusted source of provider identity.
