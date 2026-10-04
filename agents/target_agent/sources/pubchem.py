"""PubChem: map a ChEMBL compound to a PubChem CID via its InChIKey."""
from __future__ import annotations

from typing import Optional

from ..http_client import HttpClient

URL = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/inchikey/{key}/cids/JSON"


def cid_from_inchikey(http: HttpClient, inchikey: str) -> Optional[str]:
    data = http.get_json(URL.format(key=inchikey), allow_404=True)
    cids = ((data or {}).get("IdentifierList") or {}).get("CID") or []
    return str(cids[0]) if cids else None
