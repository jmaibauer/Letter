"""Fixed catalog of regulatory letter types this app knows how to draft.

Each entry's `folder` name is also the expected subfolder name under
data/example_letters/ where the user drops real example letters of that type.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class LetterType:
    id: str
    label: str
    category: str
    folder: str
    description: str


LETTER_TYPES: list[LetterType] = [
    LetterType(
        id="approval_information",
        label="Approval Information",
        category="Approval",
        folder="Approval_Information",
        description="Whether a device is approved/cleared by the regulatory authority in a given region.",
    ),
    LetterType(
        id="chemical_substance_compliance",
        label="Chemical/Substance Regulatory Compliance",
        category="Broad Regulatory Position",
        folder="Chemical_Substance_Compliance",
        description="Broad regulatory position statement covering a chemical or substance.",
    ),
    LetterType(
        id="reach_compliance",
        label="REACH Regulatory Compliance Approach",
        category="Broad Regulatory Position",
        folder="REACH",
        description="Statement of the company's approach to REACH regulatory compliance.",
    ),
    LetterType(
        id="pfas_compliance",
        label="PFAS Regulatory Compliance Approach",
        category="Broad Regulatory Position",
        folder="PFAS",
        description="Statement of the company's approach to PFAS regulatory compliance.",
    ),
    LetterType(
        id="bpa_statement",
        label="BPA Statement",
        category="Broad Regulatory Position",
        folder="BPA_Statement",
        description="Statement regarding bisphenol A (BPA) content or absence in a product.",
    ),
    LetterType(
        id="animal_origin",
        label="Animal Origin (Ficoll-Paque, BSE/TSE)",
        category="Material/Ingredient Content Declaration",
        folder="Animal_Origin",
        description="Declaration of animal-origin materials, including BSE/TSE risk statements.",
    ),
    LetterType(
        id="elemental_impurities",
        label="Elemental Impurities (cell culture products)",
        category="Material/Ingredient Content Declaration",
        folder="Elemental_Impurities",
        description="Declaration re: elemental impurities (e.g. ICH Q3D) in cell culture products.",
    ),
    LetterType(
        id="aflatoxin",
        label="Aflatoxin (chromatography resins)",
        category="Material/Ingredient Content Declaration",
        folder="Aflatoxin",
        description="Declaration of aflatoxin content/testing in chromatography resins.",
    ),
    LetterType(
        id="food_allergens",
        label="Food Allergens (chromatography resins)",
        category="Material/Ingredient Content Declaration",
        folder="Food_Allergens",
        description="Declaration regarding food allergens (e.g. FALCPA) in chromatography resins.",
    ),
    LetterType(
        id="latex_resins",
        label="Latex (chromatography resins)",
        category="Material/Ingredient Content Declaration",
        folder="Latex_Resins",
        description="Declaration of natural rubber latex content/absence in chromatography resins.",
    ),
    LetterType(
        id="gmo",
        label="GMO (chromatography resins)",
        category="Material/Ingredient Content Declaration",
        folder="GMO",
        description="Declaration regarding genetically modified organism content in chromatography resins.",
    ),
    LetterType(
        id="jatropha",
        label="Jatropha Plant-Derived Materials",
        category="Material/Ingredient Content Declaration",
        folder="Jatropha",
        description="Declaration regarding Jatropha plant-derived materials in a product.",
    ),
    LetterType(
        id="nitrosamines_resins",
        label="Nitrosamines (chromatography resins)",
        category="Material/Ingredient Content Declaration",
        folder="Nitrosamines_Resins",
        description="Declaration re: nitrosamine risk (e.g. WHO guidance) in chromatography resins.",
    ),
    LetterType(
        id="latex_kits",
        label="Latex (Sepax/Sefia kits)",
        category="Material/Ingredient Content Declaration",
        folder="Latex_Kits",
        description="Declaration of natural rubber latex content/absence in Sepax/Sefia kits.",
    ),
    LetterType(
        id="nitrosamines_kits",
        label="Nitrosamines (Sepax/Sefia kits)",
        category="Material/Ingredient Content Declaration",
        folder="Nitrosamines_Kits",
        description="Declaration re: nitrosamine risk in Sepax/Sefia kits.",
    ),
    LetterType(
        id="shelf_life",
        label="Shelf-Life Statement",
        category="Product Lifecycle/Manufacturing Facts",
        folder="Shelf_Life",
        description="Statement of a product's shelf life/expiry basis.",
    ),
    LetterType(
        id="site_of_manufacture",
        label="Site of Manufacture",
        category="Product Lifecycle/Manufacturing Facts",
        folder="Site_Of_Manufacture",
        description="Confirmation of the site(s) where a product is manufactured.",
    ),
    LetterType(
        id="environmental_sustainability",
        label="Environmental/Sustainability & Waste",
        category="Product Lifecycle/Manufacturing Facts",
        folder="Environmental_Sustainability",
        description="Statement regarding environmental, sustainability, or waste handling topics.",
    ),
    LetterType(
        id="cybersecurity",
        label="Cybersecurity/Product Security",
        category="Product Lifecycle/Manufacturing Facts",
        folder="Cybersecurity",
        description="Statement regarding product cybersecurity/product security posture.",
    ),
]

LETTER_TYPES_BY_ID = {lt.id: lt for lt in LETTER_TYPES}


def as_prompt_catalog() -> str:
    """Render the catalog as a compact list for inclusion in an LLM prompt."""
    lines = []
    for lt in LETTER_TYPES:
        lines.append(f"- id={lt.id} | {lt.label}: {lt.description}")
    return "\n".join(lines)
