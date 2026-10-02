import requests
import json
def search_chembl(target_id):
    url = "https://www.ebi.ac.uk/chembl/api/data/activity.json"

    params = {
        "target_chembl_id": target_id,
        "limit": 5
    }

    response = requests.get(url, params=params)

    print("Status:", response.status_code)

    data = response.json()

    print("RAW ACTIVITY:")
    print(data["activities"][0])

    print("Activities found:", len(data["activities"]))

    return data

def find_chembl_target(uniprot_id, target_name):
    url = "https://www.ebi.ac.uk/chembl/api/data/target.json"

    params = {
        "target_components__accession": uniprot_id,
        "limit": 20
    }

    response = requests.get(url, params=params)
    response.raise_for_status()

    data = response.json()

    for target in data["targets"]:
        if target["pref_name"].lower() == target_name.lower():
            return target["target_chembl_id"]

    return None
def get_candidate_molecules(chembl_target_id):
    url = "https://www.ebi.ac.uk/chembl/api/data/activity.json"

    params = {
        "target_chembl_id": chembl_target_id,
        "limit": 20
    }

    response = requests.get(url, params=params)
    response.raise_for_status()

    data = response.json()

    molecules = []
    seen = set()

    for activity in data["activities"]:

        chembl_id = activity["molecule_chembl_id"]

        if chembl_id in seen:
            continue

        seen.add(chembl_id)

        smiles = activity["canonical_smiles"]

        pubchem_details = get_pubchem_details(smiles)

        molecule = {
            "name": pubchem_details["name"],
            "chembl_id": chembl_id,
            "pubchem_cid": pubchem_details["pubchem_cid"],
            "smiles": smiles,
            "source": "ChEMBL"
        }

        molecules.append(molecule)

        if len(molecules) == 10:
            break

    return molecules
# def get_molecule_details(chembl_id):
#     url = f"https://www.ebi.ac.uk/chembl/api/data/molecule/{chembl_id}.json"

#     response = requests.get(url)
#     response.raise_for_status()

#     data = response.json()

#     print(data)

#     return data
def get_pubchem_details(smiles):
    url = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/smiles/property/Title,IUPACName/JSON"

    params = {
        "smiles": smiles
    }

    response = requests.get(url, params=params)
    response.raise_for_status()

    data = response.json()

    properties = data["PropertyTable"]["Properties"][0]

    return {
        "pubchem_cid": properties["CID"],
        "name": properties.get("Title")
    }

def molecule_agent(target_data):
    """
    Takes Target Agent JSON and returns candidate molecules.
    """

    target = target_data["target"]
    disease = target_data["disease"]

    print("Target:", target["name"])
    print("Disease:", disease["name"])

    chembl_id = find_chembl_target(
        target["uniprot_id"],
        target["name"]
    )

    candidate_molecules = get_candidate_molecules(chembl_id)

    print("ChEMBL Target ID:", chembl_id)
    print("Candidate molecules:", len(candidate_molecules))

    return {
        "agent": "MoleculeAgent",
        "run_id": "run_2026_10_02_001",
        "status": "success",

        "objective": "Find candidate small molecules that may interact with the identified disease-associated target.",

        "disease": {
            "name": disease["name"]
        },

        "target": {
            "name": target["name"],
            "gene_symbol": target["gene_symbol"],
            "uniprot_id": target["uniprot_id"],
            "target_type": target["target_type"]
        },

        "candidate_molecules": candidate_molecules,

        "provenance": {
            "source": "ChEMBL"
        }
    }

if __name__ == "__main__":

    target_data = {
        "disease": {
            "name": "Epidermal growth factor receptor disease"
        },

        "target": {
            "name": "Epidermal growth factor receptor",
            "gene_symbol": "EGFR",
            "uniprot_id": "P00533",
            "target_type": "protein"
        }
    }

    result = molecule_agent(target_data)

    print(json.dumps(result, indent=4))
    # get_molecule_details("CHEMBL68920")

   

