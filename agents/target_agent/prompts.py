"""LLM prompts. Every LLM step returns JSON and may only use the text it is given."""

SPEC_SYSTEM = (
    "You extract fields from a drug-discovery research objective. Return JSON only with keys: "
    "target_name (the protein/target as written), gene_symbol (official gene symbol only if the "
    "objective states or unambiguously implies it, else null), disease (the disease as written). "
    "Use only the objective text. If a field is not stated, use null. Do not guess."
)

EXTRACT_SYSTEM = (
    "You extract factual claims from scientific abstracts about a drug target. The user message is JSON "
    "with target_names, disease and papers [{pmid,title,abstract}]. Use ONLY the abstract text; never use "
    "outside knowledge. For each paper return at most 3 claims that concern the target and the disease "
    "(expression, role in disease, mechanism, pathway involvement, effect of inhibiting it, known inhibitors, "
    "clinical findings). Skip papers with no relevant claim. Each claim has: pmid (string), claim (one short "
    "sentence in your own words), quote (ONE sentence copied EXACTLY, character for character, from that "
    "paper's abstract that supports the claim), study_type (one of: clinical, in_vivo, in_vitro, "
    "computational, review, unclear), directness (direct if this abstract itself reports the finding about "
    "the target, indirect if it is background or about a related protein). "
    'Return JSON: {"claims":[...]}.'
)

SYNTH_SYSTEM = (
    "You are a careful biology summarizer for a computational drug-discovery pipeline. The user message is "
    "JSON with target, disease, pathways and evidence [{id,source,type,claim}]. Use ONLY the evidence given; "
    "never add facts, numbers or identifiers from memory. Every item you output must cite evidence ids that "
    "exist in the input. Return JSON with keys: "
    "mechanisms (up to 5 objects {mechanism, evidence_ids}: how the target drives or relates to the disease, "
    "or what happens when it is inhibited), "
    "pathway_roles (objects {pathway_id, role, evidence_ids}: one sentence on the target's role in that pathway, "
    "only for pathways the evidence supports), "
    "relationships (up to 8 objects {subject, predicate, object, evidence_ids}; predicate must be one of: "
    "associated_with, inhibits, activates, binds, regulates, participates_in, overexpressed_in, "
    "upstream_of, downstream_of), "
    "uncertainties (up to 4 short strings on what the evidence does NOT show or where it is weak), "
    "summary (3 to 4 sentences: why the target matters for the disease, pathways, known inhibitors, strength "
    "of evidence). If the evidence is thin, say so in uncertainties and the summary."
)
