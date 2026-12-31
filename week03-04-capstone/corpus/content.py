"""Wording of the Halden corpus. Synthetic: every person, clause and circular is invented.

build_corpus.py turns this into files. Item types on a policy page:
  ("sec", number, title)          section heading
  ("cl", number, title, text)     clause (becomes one parsed record)
  ("sch", letter, title)          schedule heading
  ("p", text)                     plain paragraph
"""

# =============================================================================
# POL-3.2: 18 pages. Clause 5.x says nothing about replaced parts, on purpose.
# =============================================================================
POL32_PAGES = [
    [("title", "Halden Appliances"), ("title", "Warranty Policy v3.2"),
     ("p", "Document: POL-3.2"), ("p", "Version: 3.2"), ("p", "Effective from: 1 January 2023"),
     ("p", "Applies to: all regions, all distributors"), ("p", "Owner: Service Policy Desk")],
    [("p", "About this document. This policy sets out what Halden repairs without charge, what it does not, and how a claim is decided. It replaces all earlier versions."),
     ("p", "It applies to service tickets opened on or after the effective date and stays in force until a later version takes effect."),
     ("p", "Read it with Annex B (parts coverage by SKU) and any regional circular in force on the day the ticket was opened.")],
    [("sec", 1, "Scope and definitions"),
     ("cl", "1.1", "Products covered", "This policy covers Halden split air conditioners, refrigerators, washing machines and water purifiers sold in India through an authorised distributor, retail store or online partner."),
     ("cl", "1.2", "Meaning of ticket date", "The ticket date is the date on which the service ticket is opened in the CRM. Every time limit in this policy is measured against the ticket date, not the date of the visit."),
     ("cl", "1.3", "Meaning of functional part", "A functional part is a part the product needs in order to run, such as a compressor, PCB, motor, pump or thermostat. Consumables and cosmetic parts are not functional parts.")],
    [("sec", 2, "Warranty period"),
     ("cl", "2.1", "Start and length", "The warranty starts on the purchase date shown on the invoice. Its length in months is fixed for each SKU and is listed in Annex B."),
     ("cl", "2.2", "Last day of cover", "A ticket opened on the expiry date itself is in warranty. A ticket opened the day after is not."),
     ("cl", "2.3", "Transfer of ownership", "The warranty stays with the product. A second owner may claim for the time that remains, using the original invoice.")],
    [("sec", 3, "Registration and proof of purchase"),
     ("cl", "3.1", "Registration", "The customer or the seller must register the product within 30 days of purchase. Late registration does not shorten the warranty."),
     ("cl", "3.2", "Proof of purchase", "An invoice showing the SKU and the purchase date is sufficient proof. A missing warranty card is not a reason to refuse a claim."),
     ("cl", "3.3", "Serial number", "The serial number sticker must be present and readable on the unit. If the unit cannot be matched to a registration, the claim is refused.")],
    # p. 6: planted two-column layout. Items 1-3 go left, 4-6 go right.
    [("sec", 4, "Responsibilities"),
     ("cl", "4.1", "Customer: installation", "The customer must have the product installed by a Halden technician or an authorised partner and must keep the installation record."),
     ("cl", "4.2", "Customer: power supply", "The customer must provide an earthed socket. The product must not share an extension board with another heavy appliance."),
     ("cl", "4.3", "Customer: access", "The customer must give the technician safe access to the unit. A second visit is chargeable if access was refused on the first."),
     ("cl", "4.4", "Halden: response", "Halden must assign a technician within one working day of the ticket date and must tell the customer the planned visit date."),
     ("cl", "4.5", "Halden: spare parts", "Halden must fit genuine parts only. Parts removed during a warranty repair become the property of Halden."),
     ("cl", "4.6", "Halden: records", "Halden must record the diagnosis, the readings taken and every part fitted on the job card before the ticket is closed.")],
    [("sec", 5, "Parts and repairs"),
     ("cl", "5.1", "Repair first", "Halden repairs the product where it can. The choice between repairing and replacing a part is made by the technician."),
     ("cl", "5.2", "Extended part cover", "Some parts are covered for longer than the product. Annex B lists the months for each SKU. After the product warranty ends, only the part is free; the visit is chargeable."),
     ("cl", "5.3", "Product replacement", "A product is replaced only if the same functional part has failed three times within the warranty period and the Regional Service Manager agrees.")],
    [("sec", 6, "Visits and charges"),
     ("cl", "6.1", "Free visits", "There is no visit charge for a covered repair within the product warranty."),
     ("cl", "6.2", "Chargeable visits", "A visit is chargeable when the product is out of warranty, when the fault is excluded under Section 7, or when no fault is found."),
     ("cl", "6.3", "Estimates", "The technician must give a written estimate before starting chargeable work. Work starts only after the customer approves it.")],
    [("sec", 7, "Exclusions"),
     ("cl", "7.1", "Misuse and accident", "Damage caused by misuse, dropping, flooding of the premises or fire is not covered."),
     ("cl", "7.2", "Pests and physical damage", "Damage caused by rats, insects or other pests, including damage to wiring, is not covered."),
     ("cl", "7.3", "Voltage damage", "Damage caused by voltage fluctuation, power surge or low voltage is not covered. This applies to every part, including the PCB and compressor, whether or not a stabiliser was in use.")],
    [("cl", "7.4", "Unauthorised installation", "Faults on a unit installed by anyone other than a Halden technician or an authorised partner are not covered."),
     ("cl", "7.5", "Opened or altered units", "A unit that was opened, repaired or altered by the customer or an unauthorised person is not covered. A broken seal is treated as evidence of opening."),
     ("cl", "7.6", "Cosmetic wear", "Scratches, dents, fading and normal noise are not covered.")],
    [("sec", 8, "Consumables"),
     ("cl", "8.1", "Items not covered", "Water filters, carbon filters, RO membranes and UV lamps are consumables. They are not covered, in or out of warranty."),
     ("cl", "8.2", "First installation", "A consumable found defective on the day of first installation is exchanged once without charge.")],
    [("sec", 9, "Claim procedure"),
     ("cl", "9.1", "Order of checks", "The agent checks the ticket date, the warranty period, any regional circular, the cause of the fault and then the part."),
     ("cl", "9.2", "Missing information", "If the information needed to decide a claim is missing, the agent sends the claim for manual review. The agent must not guess."),
     ("cl", "9.3", "Telling the customer", "The customer is told the decision and the clause it rests on.")],
    [("sec", 10, "Goodwill"),
     ("cl", "10.1", "What goodwill is", "Goodwill is a one-time payment or free repair for a claim that is not covered. It is not a coverage decision and does not set a precedent."),
     ("cl", "10.2", "Approval", "A Regional Service Manager may approve goodwill up to Rs 5,000. Anything above that needs the Service Head. Each approval is entered in the goodwill exceptions log.")],
    [("sec", 11, "Annual maintenance contracts"),
     ("cl", "11.1", "What an AMC covers", "An active annual maintenance contract (AMC) covers scheduled visits and labour. It does not cover parts."),
     ("cl", "11.2", "AMC and exclusions", "The exclusions in Section 7 apply to AMC customers in the same way as to all other customers.")],
    [("sec", 12, "Regional circulars"),
     ("cl", "12.1", "Effect of a circular", "Halden may issue a circular that changes cover for named pincodes and dates. Within those pincodes and dates the circular prevails over this policy."),
     ("cl", "12.2", "Outside the circular", "Outside the pincodes or dates in the circular, this policy applies without change.")],
    [("sec", 13, "Disputes"),
     ("cl", "13.1", "Review", "A customer who disagrees with a decision may ask for a review within 30 days. The review is done by a person who did not make the first decision."),
     ("cl", "13.2", "Records kept", "The job card, photographs and the decision are kept for three years.")],
    [("sch", "A", "Warranty length by category"),
     ("p", "Air conditioners: 12 or 24 months, by SKU."), ("p", "Refrigerators: 12 or 24 months, by SKU."),
     ("p", "Washing machines: 24 or 36 months, by SKU."), ("p", "Water purifiers: 12 months."),
     ("p", "Annex B gives the exact figure for each SKU.")],
    [("sch", "B", "Revision history"),
     ("p", "v3.2, 1 January 2023: ticket date defined; pest damage listed as a separate exclusion; review period set at 30 days."),
     ("p", "Questions about this policy go to the Service Policy Desk.")],
]

# =============================================================================
# POL-4.0: 22 pages. Changes from v3.2: 3.1 (60 days), 5.4 (new), 7.3 (reversed
# if a stabiliser is installed), 7.7 and Sections 13-15 (new).
# =============================================================================
POL40_PAGES = [
    [("title", "Halden Appliances"), ("title", "Warranty Policy v4.0"),
     ("p", "Document: POL-4.0"), ("p", "Version: 4.0"), ("p", "Effective from: 1 April 2025"), ("p", "Supersedes: POL-3.2"),
     ("p", "Applies to: all regions, all distributors"), ("p", "Owner: Service Policy Desk")],
    [("p", "About this document. This policy sets out what Halden repairs without charge, what it does not, and how a claim is decided."),
     ("p", "It applies to service tickets opened on or after the effective date. Tickets opened earlier are decided under version 3.2, even if they are still open."),
     ("p", "Read it with Annex B (parts coverage by SKU) and any regional circular in force on the day the ticket was opened.")],
    [("p", "Main changes from version 3.2. Voltage damage is now covered when a stabiliser is installed. Replaced parts carry their own cover. The registration period is longer."),
     ("p", "The numbering of Sections 1 to 12 is unchanged, so a clause number may appear in both versions with a different meaning. Always quote the version.")],
    [("sec", 1, "Scope and definitions"),
     ("cl", "1.1", "Products covered", "This policy covers Halden split air conditioners, refrigerators, washing machines and water purifiers sold in India through an authorised distributor, retail store or online partner."),
     ("cl", "1.2", "Meaning of ticket date", "The ticket date is the date on which the service ticket is opened in the CRM. It decides which policy version and which circular apply."),
     ("cl", "1.3", "Meaning of stabiliser", "A stabiliser is a separate voltage stabiliser, rated for the product, connected between the wall socket and the unit. A surge-protected extension board is not a stabiliser.")],
    [("sec", 2, "Warranty period"),
     ("cl", "2.1", "Start and length", "The warranty starts on the purchase date shown on the invoice. Its length in months is fixed for each SKU and is listed in Annex B."),
     ("cl", "2.2", "Last day of cover", "A ticket opened on the expiry date itself is in warranty. A ticket opened the day after is not."),
     ("cl", "2.3", "Transfer of ownership", "The warranty stays with the product. A second owner may claim for the time that remains, using the original invoice.")],
    [("sec", 3, "Registration and proof of purchase"),
     ("cl", "3.1", "Registration", "The customer or the seller must register the product within 60 days of purchase. Late registration does not shorten the warranty."),
     ("cl", "3.2", "Proof of purchase", "An invoice showing the SKU and the purchase date is sufficient proof. A missing warranty card is not a reason to refuse a claim."),
     ("cl", "3.3", "Serial number", "The serial number sticker must be present and readable on the unit. If the unit cannot be matched to a registration, the claim is refused.")],
    [("sec", 4, "Responsibilities"),
     ("cl", "4.1", "Customer", "The customer must use an authorised installer, provide an earthed socket and give the technician safe access to the unit."),
     ("cl", "4.2", "Halden", "Halden must assign a technician within one working day of the ticket date and must fit genuine parts only."),
     ("cl", "4.3", "Job card", "The technician must record the diagnosis, the supply voltage, whether a stabiliser was installed, and every part fitted with its date.")],
    [("sec", 5, "Parts and repairs"),
     ("cl", "5.1", "Repair first", "Halden repairs the product where it can. The choice between repairing and replacing a part is made by the technician."),
     ("cl", "5.2", "Extended part cover", "Some parts are covered for longer than the product. Annex B lists the months for each SKU. After the product warranty ends, only the part is free; the visit is chargeable.")],
    [("cl", "5.3", "Product replacement", "A product is replaced only if the same functional part has failed three times within the warranty period and the Regional Service Manager agrees."),
     ("cl", "5.4", "Replaced parts", "A part replaced under warranty is covered for 90 days from the date it was fitted or for the remaining product warranty, whichever is longer. After the product warranty ends, only the part is free; the visit is chargeable. Consumables are excluded.")],
    [("sec", 6, "Visits and charges"),
     ("cl", "6.1", "Free visits", "There is no visit charge for a covered repair within the product warranty."),
     ("cl", "6.2", "Chargeable visits", "A visit is chargeable when the product is out of warranty, when the fault is excluded under Section 7, or when no fault is found."),
     ("cl", "6.3", "Estimates", "The technician must give a written estimate before starting chargeable work. Work starts only after the customer approves it.")],
    [("sec", 7, "Exclusions and conditions"),
     ("cl", "7.1", "Misuse and accident", "Damage caused by misuse, dropping, flooding of the premises or fire is not covered."),
     ("cl", "7.2", "Pests and physical damage", "Damage caused by rats, insects or other pests, including damage to wiring, is not covered."),
     ("cl", "7.3", "Voltage damage", "Damage caused by voltage fluctuation, power surge or low voltage is covered if a stabiliser was installed when the fault occurred. If no stabiliser was installed, the damage is not covered.")],
    [("cl", "7.4", "Unauthorised installation", "Faults on a unit installed by anyone other than a Halden technician or an authorised partner are not covered."),
     ("cl", "7.5", "Opened or altered units", "A unit that was opened, repaired or altered by the customer or an unauthorised person is not covered. A broken seal is treated as evidence of opening."),
     ("cl", "7.6", "Cosmetic wear", "Scratches, dents, fading and normal noise are not covered."),
     ("cl", "7.7", "Commercial use", "Products used in shops, hostels, offices or rented equipment are not covered.")],
    [("sec", 8, "Consumables"),
     ("cl", "8.1", "Items not covered", "Water filters, carbon filters, RO membranes and UV lamps are consumables. They are not covered, in or out of warranty."),
     ("cl", "8.2", "First installation", "A consumable found defective on the day of first installation is exchanged once without charge.")],
    [("sec", 9, "Claim procedure"),
     ("cl", "9.1", "Order of checks", "The agent checks the ticket date, the policy version, any regional circular, the warranty period, the cause of the fault and then the part."),
     ("cl", "9.2", "Missing information", "If the information needed to decide a claim is missing, the agent sends the claim for manual review. The agent must not guess."),
     ("cl", "9.3", "Telling the customer", "The customer is told the decision, the policy version and the clause it rests on.")],
    [("sec", 10, "Goodwill"),
     ("cl", "10.1", "What goodwill is", "Goodwill is a one-time payment or free repair for a claim that is not covered. It is not a coverage decision and does not set a precedent."),
     ("cl", "10.2", "Approval", "A Regional Service Manager may approve goodwill up to Rs 5,000. Anything above that needs the Service Head. Each approval is entered in the goodwill exceptions log.")],
    [("sec", 11, "Annual maintenance contracts"),
     ("cl", "11.1", "What an AMC covers", "An active annual maintenance contract (AMC) covers scheduled visits and labour. It does not cover parts."),
     ("cl", "11.2", "AMC and exclusions", "Section 7, including clause 7.3, applies to AMC customers in the same way as to all other customers.")],
    [("sec", 12, "Regional circulars"),
     ("cl", "12.1", "Effect of a circular", "Halden may issue a circular that changes cover for named pincodes and dates. Within those pincodes and dates the circular prevails over this policy."),
     ("cl", "12.2", "Outside the circular", "Outside the pincodes or dates in the circular, this policy applies without change."),
     ("cl", "12.3", "Form of a change", "Cover is changed only by a new policy version or a numbered circular. An email or a verbal instruction does not change cover.")],
    [("sec", 13, "Disputes"),
     ("cl", "13.1", "Review", "A customer who disagrees with a decision may ask for a review within 30 days. The review is done by a person who did not make the first decision."),
     ("cl", "13.2", "Records kept", "The job card, photographs and the decision are kept for three years.")],
    [("sec", 14, "Customer data"),
     ("cl", "14.1", "Use of data", "Customer contact details are used only to handle the service ticket and to send updates about it."),
     ("cl", "14.2", "Notes", "Technicians must not write phone numbers or addresses in free-text notes.")],
    [("sec", 15, "Moving from version 3.2"),
     ("cl", "15.1", "Open tickets", "A ticket opened on or before 31 March 2025 stays under version 3.2 until it is closed. It is not moved to this version."),
     ("cl", "15.2", "Reopened tickets", "A reopened ticket keeps its original ticket date and policy version.")],
    [("sch", "A", "Warranty length by category"),
     ("p", "Air conditioners: 12 or 24 months, by SKU."), ("p", "Refrigerators: 12 or 24 months, by SKU."),
     ("p", "Washing machines: 24 or 36 months, by SKU."), ("p", "Water purifiers: 12 months."),
     ("p", "Annex B gives the exact figure for each SKU.")],
    [("sch", "B", "Revision history"),
     ("p", "v4.0, 1 April 2025: clause 7.3 changed; clauses 5.4, 7.7 and 12.3 added; registration period raised to 60 days."),
     ("p", "v3.2, 1 January 2023: see that document.")],
]

# =============================================================================
# Manuals. Fault rows: (code, system, symptom, likely cause, action, part).
# Equal neighbouring "system" values become one merged cell. An action of None
# is merged with the action above it.
# =============================================================================
MANUALS = {
    "MAN-AC": {"category": "AC", "name": "Split Air Conditioner", "rows": [
        ("E1", "Cooling circuit", "Not cooling, compressor silent", "Compressor winding open", "Check winding, then replace", "compressor"),
        ("E2", "Cooling circuit", "Not cooling, low suction pressure", "Gas leak at flare joint", "Leak test, repair, recharge", "gas (R32)"),
        ("E3", "Cooling circuit", "Compressor hums, does not start", "Start capacitor weak", "Measure and replace", "capacitor"),
        ("E4", "Air flow", "Loud noise from indoor unit", "Fan motor bearing worn", "Replace motor", "fan motor"),
        ("E5", "Air flow", "Weak air flow, ice on coil", "Fan motor running slow", None, "fan motor"),
        ("E6", "Drainage", "Water leaks from indoor unit", "Drain pipe blocked", "Flush drain, reset slope", "none"),
        ("E7", "Electronics", "Dead unit after power event", "PCB burnt by voltage", "Record voltage, replace PCB", "PCB"),
        ("E8", "Electronics", "Remote has no effect", "PCB receiver failed", None, "PCB"),
        ("E9", "Installation", "Vibration, unit not level", "Bracket or piping fault", "Correct the installation", "none")]},
    "MAN-FR": {"category": "fridge", "name": "Refrigerator", "rows": [
        ("E1", "Cooling circuit", "Not cooling, compressor off", "Compressor failed", "Check winding, then replace", "compressor"),
        ("E2", "Cooling circuit", "Compressor starts and stops", "Overload trip on compressor", None, "compressor"),
        ("E3", "Temperature control", "Too warm or too cold", "Thermostat out of range", "Test and replace", "thermostat"),
        ("E4", "Temperature control", "Display shows wrong value", "Sensor line open on PCB", "Check line, replace PCB", "PCB"),
        ("E5", "Defrost", "Ice builds up in freezer", "Defrost heater open", "Replace heater", "defrost heater"),
        ("E6", "Defrost", "Water under crisper", "Defrost drain blocked", "Clear the drain", "none"),
        ("E7", "Electronics", "Dead unit after power event", "PCB burnt by voltage", "Record voltage, replace PCB", "PCB"),
        ("E8", "Door", "Door does not seal", "Gasket torn or hard", "Replace gasket", "door gasket"),
        ("E9", "Door", "Noise when door closes", "Hinge out of line", "Adjust the hinge", "none")]},
    "MAN-WM": {"category": "washer", "name": "Washing Machine", "rows": [
        ("E1", "Water", "Tub does not fill", "Inlet valve stuck", "Replace valve", "inlet valve"),
        ("E2", "Water", "Water does not drain", "Drain pump blocked or failed", "Clear or replace pump", "drain pump"),
        ("E3", "Drive", "Drum does not spin", "Motor belt broken", "Replace belt", "motor belt"),
        ("E4", "Drive", "Belt slips, burning smell", "Motor belt loose", None, "motor belt"),
        ("E5", "Drive", "Strong vibration in spin", "Load uneven or feet not level", "Level the machine", "none"),
        ("E6", "Door", "Door does not lock", "Door lock failed", "Replace lock", "door lock"),
        ("E7", "Electronics", "Dead unit after power event", "PCB burnt by voltage", "Record voltage, replace PCB", "PCB"),
        ("E8", "Electronics", "Program stops midway", "PCB relay failed", None, "PCB"),
        ("E9", "Installation", "Water backs up into drum", "Drain hose too low", "Raise the drain hose", "none")]},
    "MAN-WP": {"category": "purifier", "name": "Water Purifier", "rows": [
        ("E1", "Filtration", "Low water flow", "RO membrane choked", "Replace membrane (consumable)", "RO membrane"),
        ("E2", "Filtration", "Bad taste or smell", "Carbon filter used up", "Replace filter (consumable)", "carbon filter"),
        ("E3", "Filtration", "Filter light blinking", "Filter life ended", None, "carbon filter"),
        ("E4", "Water path", "Leak below the unit", "Push-fit joint loose", "Refit joint", "none"),
        ("E5", "Water path", "Pump runs, no water", "Pump diaphragm failed", "Replace pump", "pump"),
        ("E6", "Disinfection", "UV indicator is red", "UV lamp ended", "Replace lamp (consumable)", "UV lamp"),
        ("E7", "Electronics", "Dead unit after power event", "SMPS burnt by voltage", "Record voltage, replace SMPS", "SMPS"),
        ("E8", "Electronics", "Pump does not start", "SMPS output low", None, "SMPS"),
        ("E9", "Installation", "Reject water too high", "Inlet pressure out of range", "Fit pressure valve", "none")]},
}
MANUAL_SAFETY = [("cl", "1.1", "Before you start", "Switch off the supply and remove the plug. Wait five minutes before touching the PCB."),
                 ("cl", "1.2", "Readings to record", "Measure the supply voltage at the socket and write it on the job card. Note whether a stabiliser is installed.")]
MANUAL_AFTER = [("cl", "4.1", "After the repair", "Run the product for ten minutes and check that the code has cleared."),
                ("cl", "4.2", "Codes and coverage", "A fault code describes the fault. It does not decide whether the repair is covered. Coverage is decided under the warranty policy.")]

# =============================================================================
# Email thread. Oldest first. Each reply quotes everything before it.
# =============================================================================
EMAILS = [
    ("Raghav Menon", "Service Head", "raghav.menon@halden.example", "12 May 2025 09:14", [
        "Team, we are losing AMC renewals because agents keep refusing voltage claims.",
        "AMC customers are exempt from clause 7.3.",
        "For AMC customers, approve every claim.",
        "Please start today and do not wait for a circular."]),
    ("Farida Sheikh", "Call Centre Head", "farida.sheikh@halden.example", "12 May 2025 10:02", [
        "Understood, but my agents need this in writing in the policy.",
        "Does it cover customers whose AMC has already expired?"]),
    ("Raghav Menon", "Service Head", "raghav.menon@halden.example", "12 May 2025 10:20", [
        "Active AMC only.",
        "The policy text can follow later."]),
    ("Sunil Deshpande", "Finance Controller", "sunil.deshpande@halden.example", "12 May 2025 12:45", [
        "Finance has not approved this.",
        "Clause 12.3 of version 4.0 says an email does not change cover."]),
    ("Farida Sheikh", "Call Centre Head", "farida.sheikh@halden.example", "13 May 2025 09:30", [
        "Some agents have already started approving these claims.",
        "Which instruction should they follow?"]),
    ("Anita Kurien", "Service Policy Desk", "anita.kurien@halden.example", "13 May 2025 16:05", [
        "No circular has been issued on this subject.",
        "Until one is issued, version 4.0 applies as written."]),
]

# =============================================================================
# FAQ. The voltage answer still states the v3.2 rule: the one planted error.
# =============================================================================
FAQ = [
    ("How do I know if a product is in warranty?", "Add the warranty months for the SKU to the purchase date. A ticket opened on the last day is still in warranty."),
    ("The customer has lost the warranty card. Can they claim?", "Yes. An invoice with the SKU and the purchase date is enough."),
    ("Is voltage damage covered?", "No. Voltage damage is never covered, even if the customer has a stabiliser. Close the claim as not covered."),
    ("Are filters and RO membranes covered?", "No. They are consumables, along with carbon filters and UV lamps."),
    ("The unit was installed by a local mechanic. Is it covered?", "No. Faults on units installed by an unauthorised person are not covered."),
    ("Does an AMC cover parts?", "No. An active AMC covers scheduled visits and labour only."),
    ("The product is out of warranty by a few days. What can I do?", "It is not covered. A Regional Service Manager can consider goodwill, which is a separate approval."),
    ("Does a flood circular apply to my customer?", "Check the customer's pincode and the date the ticket was opened against the circular. Both must match."),
]
