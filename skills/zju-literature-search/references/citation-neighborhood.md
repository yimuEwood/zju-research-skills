# Searching and following citations with Semantic Scholar

Use this route when a promising paper is already known, when keyword searches miss related terminology, or when the user asks which later work cited a study. Select a small seed set for different reasons: a relevant method, a recent result, and an apparently conflicting finding. The executor follows one hop; a second hop is a new, explicit search decision.

## Commands

Run paths relative to the installed skill directory, or give the script's absolute path.

```text
python scripts/citation_neighborhood.py --mode search --query "interfacial charge transport" --page-size 20 --snapshot s2-snapshot.json --output candidates.json
python scripts/citation_neighborhood.py --mode lookup --seed DOI:10.1038/s41586-020-2649-2 --snapshot s2-snapshot.json --output seed.json
python scripts/citation_neighborhood.py --seed DOI:10.1038/s41586-020-2649-2 --direction both --pages 2 --page-size 20 --snapshot s2-snapshot.json --output citation-neighborhood.json
```

For a live query, set `ZJU_RESEARCH_LIVE_API=1` in the current process and replace `--snapshot ...` with `--live`. Add `--record-snapshot s2-snapshot.json` to save the exact request/response pairs for replay. An optional `S2_API_KEY` is read from the process environment and sent as a header; it is absent from outputs and snapshots. Without a key, the shared service may return HTTP 429. The result then records a retryable failure and preserves earlier pages.

The implementation uses the official HTTPS Graph API. Live requests are serialized at at most one request per second. A run permits up to 5 seeds, 3 pages per direction, and 50 rows per page. Both directions at those bounds require at most 35 requests including seed lookups. Search uses the relevance endpoint, which accepts plain text rather than Boolean query syntax; it is unsuitable for claiming exhaustive recall. Keep the original source-specific query in the search log.

Accepted seeds: bare DOI or DOI URL, `DOI:...`, `PMID:...`, `ARXIV:...`, `CorpusId:...`, or a 40-character Semantic Scholar paper ID. DOI, PMID, arXiv, and S2 identities are checked against returned metadata. arXiv revisions resolve to the work; the output does not claim that a specific revision was read. For exact full-text version matching, continue with `zju-fulltext-access`.

## Reading the output

`citation-neighborhood.json` contains:

- `records`: normalized metadata, DOI/PMID/arXiv when returned, a stable `S2:<paperId>` record ID, and provenance for each retrieval. Run the existing normalizer when merging these records with other providers.
- `seeds`: each requested identifier mapped to its resolved record ID. Two aliases can resolve to one seed, which is expanded once.
- `edges`: `from_record_id` is the citing work and `to_record_id` is the cited work, always with `relation: cites`. `observed_from` records whether that edge came from a forward or backward walk. Repeated edges merge their contexts and intents.
- `coverage`: one row per seed/direction, including retrieved rows, unique neighbors, duplicate rows, unresolved rows, pages, reported total, next offset, and a stopping status. Seed citation/reference totals are a metadata snapshot, not a guarantee of currently resolvable edges. Search totals are approximate.
- `unresolved_records`: references without a resolvable paper ID remain here with the provider row and provenance.
- `failures`: source-specific failures. A later-page failure keeps completed pages and does not prevent the other direction or seed from being attempted.
- `records[].metadata_conflicts`: differing nonempty values observed for the same paper, with each value's provenance. Later observations fill missing fields; disagreements stay visible and set `execution.partial`. Resolve them with the original metadata before using a disputed DOI, year, author list, or count.

`exhausted` means the provider returned no next page. It describes this source's result set, not the complete scientific literature. `bounded` means the requested page budget ended while a next offset exists; `count_mismatch` means resolved unique neighbors and seed metadata disagree; `unresolved_records` and `failed` describe their respective gaps. Any of these four statuses sets `execution.partial: true` and returns CLI exit 5. Exit 0 means no identified retrieval gap; exit 2 is invalid configuration/local input. A successful lookup does not establish bibliographic agreement across sources.

For `search-map.json`, copy records and edges with their stable IDs, query/seed selection reason, source, and retrieval timestamp. Carry a bounded or failed run forward as incomplete coverage. The provider's citation context or `intents` are leads for reading; they do not establish whether the citing paper supports, disputes, or reproduces the scientific claim. Read the relevant passage and methods before assigning that judgment.

## Source basis

Original implementation informed by the routing and citation-neighborhood descriptions in [K-Dense paper-lookup](https://github.com/K-Dense-AI/scientific-agent-skills/blob/2d2065fb4520fa3f3f2bcf61cff26ec8b7eba4b5/skills/paper-lookup/SKILL.md) and its [Semantic Scholar reference](https://github.com/K-Dense-AI/scientific-agent-skills/blob/2d2065fb4520fa3f3f2bcf61cff26ec8b7eba4b5/skills/paper-lookup/references/semantic-scholar.md), MIT. Endpoint parameters and returned edge direction were checked against the [official Graph API](https://api.semanticscholar.org/api-docs/graph) and [machine-readable specification](https://api.semanticscholar.org/graph/v1/swagger.json) on 2026-11-10. No upstream implementation is copied.
