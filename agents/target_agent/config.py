"""Configuration for the MolecuLens Biology/Target Agent."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Config:
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_url: str = "https://api.groq.com/openai/v1/chat/completions"
    organism_id: int = 9606          # 9606 = Homo sapiens
    max_papers: int = 10
    max_ligands: int = 8
    max_pathways: int = 8
    max_pdb: int = 10
    cache_dir: str = ".cache/moleculens"
    output_dir: str = "outputs"
    contact_email: str = ""
    http_timeout: float = 30.0
    retries: int = 3
    retry_backoff: float = 1.5       # seconds, doubled each retry
    use_cache: bool = True

    @classmethod
    def from_env(cls) -> "Config":
        try:
            from dotenv import load_dotenv

            load_dotenv(Path(__file__).resolve().parent / ".env", override=True)
        except ImportError:
            pass
        e = os.environ.get
        d = cls()
        return cls(
            groq_api_key=e("GROQ_API_KEY", ""),
            groq_model=e("GROQ_MODEL", d.groq_model),
            organism_id=int(e("ORGANISM_ID", d.organism_id)),
            max_papers=int(e("MAX_PAPERS", d.max_papers)),
            max_ligands=int(e("MAX_LIGANDS", d.max_ligands)),
            max_pathways=int(e("MAX_PATHWAYS", d.max_pathways)),
            cache_dir=e("CACHE_DIR", d.cache_dir),
            output_dir=e("OUTPUT_DIR", d.output_dir),
            contact_email=e("CONTACT_EMAIL", ""),
        )
