"""Planted bugs for tests/state_models/test_green_bond_results.py: scripts/state_model_mutants.py plants each one in a copy of backend/ and the test file must catch it.
One bug per line. `id` is "<rule id>-<n>", the rule that has to notice it; `file` is the code that gets the edit, `find` must occur there exactly once."""

# fmt: off
MUTANTS = [
    {"id": "G1-1", "file": "arp/domains/argus/green_bonds/sign_off.py", "find": "    if row.released_by:\n", "replace": "    if False:\n"},
    {"id": "G2-1", "file": "arp/domains/argus/green_bonds/sign_off.py", "find": "    if needs_second_person(by, [row.saved_by], approves_own):\n", "replace": "    if False:\n"},
    {"id": "G4-1", "file": "arp/domains/argus/green_bonds/intake.py", "find": "case((same, ImpactPoolBond.confirmed_by), else_=null())", "replace": "ImpactPoolBond.confirmed_by"},
    {"id": "G5-1", "file": "arp/domains/argus/green_bonds/service.py", "find": "sign_off.missing_in_saved(saved.result, CalculationInput.model_validate(row.inputs))", "replace": "sign_off.missing_for_release(session, row)"},
    {"id": "G6-1", "file": "arp/domains/argus/green_bonds/sign_off.py", "find": "if _outdated(session, row, data) else []", "replace": "if False else []"},
]
# fmt: on
