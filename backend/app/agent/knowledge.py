"""Product care notes retrieved for the claim judge (RAG over a fixed, repo-owned synthetic corpus).

The notes only help the judge apply REFUND_ELIGIBILITY_POLICY to a product; they never grant authority.
Each note lists English and Bengali names so a ticket in either language finds it by keyword.
"""
import re

PRODUCT_NOTES = [
    ("Laptop", "laptop notebook computer ল্যাপটপ কম্পিউটার",
     ("Screen cracks found when the box is first opened are shipping damage. Liquid spills, drops and pressure "
      "cracks after use are customer damage. Failing to power on out of the box with a charged battery is a defect.")),
    ("Wireless headphones", "headphones headphone earphones হেডফোন ইয়ারফোন",
     ("Sound or pairing faults under normal use are defects. Sweat or water damage is customer damage: these "
      "headphones are not water resistant. Broken headbands with no shipping damage to the box are customer damage.")),
    ("Smartwatch", "smartwatch watch ঘড়ি স্মার্টওয়াচ",
     ("Water resistant for rain and hand washing, not for swimming or showers. Fogging after swimming is "
      "customer damage. Failing to charge with the included cable is a defect. Cut or torn straps are customer damage.")),
    ("Office equipment", "printer printers office equipment bulk প্রিন্টার অফিস",
     "Bulk orders ship with a packing slip; fewer units than the slip lists means items are missing."),
    ("Water bottle", "water bottle flask বোতল পানির",
     ("Hand wash only: it is not dishwasher safe, so a warped lid or peeled coating after a dishwasher is customer "
      "damage. A lid that leaks when closed with normal use is a defect. Dents from dropping are customer damage.")),
    ("Desk lamp", "desk lamp light bulb ল্যাম্প বাতি",
     ("A lamp that does not light with the included bulb is a defect. Broken glass shades found on unboxing are "
      "shipping damage.")),
    ("Cotton t-shirt", "t-shirt tshirt shirt টি-শার্ট শার্ট",
     ("Wash cold. Shrinking after a hot wash or tumble dry is customer damage. Wrong size sent is a wrong item; "
      "choosing the wrong size is a change of mind.")),
    ("Bluetooth speaker", "bluetooth speaker স্পিকার",
     ("Splash resistant, not waterproof: damage after submersion is customer damage. No sound or no pairing under "
      "normal use is a defect.")),
    ("Backpack", "backpack bag ব্যাগ ব্যাকপ্যাক",
     "Broken zips or seams within normal use are defects. Tears from overloading beyond 20 kg are customer damage."),
    ("Ceramic mug set", "ceramic mug mugs cup মগ কাপ",
     ("Microwave and dishwasher safe. Mugs broken inside an intact box are packing damage. Chips after use are "
      "customer damage.")),
    ("Running shoes", "running shoes shoe sneakers জুতা",
     "Soles separating within normal running use are defects. Wear from use and wrong size chosen are not covered."),
]



def _mentions(text: str, name: str) -> bool:
    # Bengali nouns take suffixes (ঘড়িটি), so they match as substrings; English names match whole words.
    return name in text if not name.isascii() else re.search(r"\b" + re.escape(name) + r"s?\b", text) is not None


def retrieve(ticket_text: str, limit: int = 2) -> list[str]:
    """Notes for the products the ticket names, most name matches first.

    shortcut: keyword matching over a handful of notes; move to SQLite FTS5 or embeddings if the corpus grows.
    """
    text = ticket_text.lower()
    scored = []
    for title, names, body in PRODUCT_NOTES:
        hits = sum(_mentions(text, name) for name in names.split())
        if hits:
            scored.append((-hits, title, body))
    return [f"{title}: {body}" for _, title, body in sorted(scored)[:limit]]
